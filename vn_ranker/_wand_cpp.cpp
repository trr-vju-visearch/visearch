// Zero-copy C++17 WAND top-k extension for ViSearch (F3, T5, N2, N3).
// Matches vn_ranker/wand.py and vn_ranker/scoring.py bit-for-bit (Shewchuk fsum + exact op order).

#ifndef NOMINMAX
#define NOMINMAX
#endif
#define PY_SSIZE_T_CLEAN
#include <Python.h>

#include <algorithm>
#include <cmath>
#include <cstdint>
#include <cstring>
#include <limits>
#include <memory>
#include <queue>
#include <vector>

namespace {

constexpr uint64_t NO_MORE_DOCS = uint64_t{1} << 62;
constexpr double FLOAT_EPS = 1e-12;

struct BufferGuard {
    Py_buffer view{};
    bool active = false;

    bool acquire(PyObject* obj, const char* name) {
        if (PyObject_GetBuffer(obj, &view, PyBUF_SIMPLE | PyBUF_FORMAT) != 0) {
            return false;
        }
        active = true;
        if (view.len % static_cast<Py_ssize_t>(sizeof(uint32_t)) != 0) {
            PyErr_Format(PyExc_ValueError, "%s buffer size is not a multiple of uint32", name);
            return false;
        }
        if (view.format != nullptr && std::strcmp(view.format, "I") != 0 &&
            std::strcmp(view.format, "L") != 0) {
            // Allow unsigned 32-bit arrays/bytes; reject mismatched formats explicitly.
            if (view.itemsize != static_cast<Py_ssize_t>(sizeof(uint32_t))) {
                PyErr_Format(PyExc_ValueError, "%s buffer must hold 32-bit uint32 items", name);
                return false;
            }
        }
        return true;
    }

    const uint32_t* data() const {
        return reinterpret_cast<const uint32_t*>(view.buf);
    }

    size_t size() const {
        return static_cast<size_t>(view.len) / sizeof(uint32_t);
    }

    ~BufferGuard() {
        if (active) {
            PyBuffer_Release(&view);
        }
    }
};

// Exact Shewchuk floating-point summation matching Python's math.fsum (no -ffast-math).
class ExactSum {
    double partials_[32];
    int n_ = 0;
    std::vector<double> overflow_;

    double* data() { return overflow_.empty() ? partials_ : overflow_.data(); }

public:
    void clear() {
        n_ = 0;
        overflow_.clear();
    }

    void add(double x) {
        if (x == 0.0) return;
        int i = 0;
        double* p = data();
        for (int j = 0; j < n_; ++j) {
            double y = p[j];
            if (std::fabs(x) < std::fabs(y)) {
                std::swap(x, y);
            }
            double hi = x + y;
            double lo = y - (hi - x);
            if (lo != 0.0) {
                p[i++] = lo;
            }
            x = hi;
        }
        if (i < n_) {
            p[i++] = x;
            n_ = i;
        } else if (overflow_.empty() && n_ < 32) {
            partials_[n_++] = x;
        } else {
            if (overflow_.empty()) {
                overflow_.assign(partials_, partials_ + n_);
            }
            overflow_.push_back(x);
            n_ = static_cast<int>(overflow_.size());
        }
    }

    double value() const {
        if (n_ == 0) return 0.0;
        const double* p = overflow_.empty() ? partials_ : overflow_.data();
        int n = n_;
        double hi = p[--n];
        double lo = 0.0;
        while (n > 0) {
            double x = hi;
            double y = p[--n];
            hi = x + y;
            lo = y - (hi - x);
            if (lo != 0.0) break;
        }
        if (n > 0 && ((lo < 0.0 && p[n - 1] < 0.0) || (lo > 0.0 && p[n - 1] > 0.0))) {
            double y = lo * 2.0;
            double x = hi + y;
            double yr = x - hi;
            if (y == yr) hi = x;
        }
        return hi;
    }
};

struct TermCursor {
    BufferGuard docs_buf;
    BufferGuard tfs_buf;
    const uint32_t* doc_ids = nullptr;
    const uint32_t* tfs = nullptr;
    size_t len = 0;
    size_t idx = 0;
    uint64_t cur_doc = NO_MORE_DOCS;
    double q_weight = 0.0;
    double upper_bound = 0.0;
    double idf = 0.0;
    int64_t df = 0;

    void skip_deleted(const uint32_t* tombstones, size_t n_ts) {
        if (n_ts == 0) return;
        while (idx < len && std::binary_search(tombstones, tombstones + n_ts, doc_ids[idx])) {
            ++idx;
        }
    }

    void sync_doc() {
        cur_doc = (idx < len) ? static_cast<uint64_t>(doc_ids[idx]) : NO_MORE_DOCS;
    }

    void advance_one(const uint32_t* tombstones, size_t n_ts) {
        if (idx < len) {
            ++idx;
            skip_deleted(tombstones, n_ts);
        }
        sync_doc();
    }

    // Galloping search from idx to the smallest doc_id >= target (fast for both short and huge skips).
    void skip_to(uint64_t target, const uint32_t* tombstones, size_t n_ts) {
        if (cur_doc >= target || idx >= len) return;
        const uint32_t t32 = (target > std::numeric_limits<uint32_t>::max())
                                 ? std::numeric_limits<uint32_t>::max()
                                 : static_cast<uint32_t>(target);
        if (target > std::numeric_limits<uint32_t>::max()) {
            idx = len;
            cur_doc = NO_MORE_DOCS;
            return;
        }
        size_t lo = idx;
        size_t step = 1;
        size_t hi = lo + step;
        while (hi < len && doc_ids[hi] < t32) {
            lo = hi;
            step <<= 1;
            hi = lo + step;
        }
        if (hi > len) hi = len;
        idx = static_cast<size_t>(std::lower_bound(doc_ids + lo, doc_ids + hi, t32) - doc_ids);
        skip_deleted(tombstones, n_ts);
        sync_doc();
    }
};

struct HeapEntry {
    double score;
    uint64_t doc_id;
    // Min-heap comparator: returns true if a is BETTER than b, so worst sits at top().
    bool operator()(const HeapEntry& a, const HeapEntry& b) const {
        if (a.score != b.score) return a.score > b.score;
        return a.doc_id < b.doc_id;
    }
};

inline bool is_better(double s_new, uint64_t d_new, const HeapEntry& worst) {
    if (s_new != worst.score) return s_new > worst.score;
    return d_new < worst.doc_id;
}

static PyObject* py_wand_search(PyObject* /*self*/, PyObject* args) {
    PyObject* terms_obj = nullptr;
    PyObject* doc_lengths_obj = nullptr;
    Py_ssize_t n_docs = 0;
    double avgdl = 0.0;
    Py_ssize_t k = 10;
    const char* model_cstr = "bm25";
    double k1 = 1.2;
    double b = 0.75;
    PyObject* tombstones_obj = Py_None;

    if (!PyArg_ParseTuple(
            args,
            "OOndnsdd|O",
            &terms_obj,
            &doc_lengths_obj,
            &n_docs,
            &avgdl,
            &k,
            &model_cstr,
            &k1,
            &b,
            &tombstones_obj)) {
        return nullptr;
    }
    if (k <= 0 || n_docs <= 0) {
        return Py_BuildValue("([]nnn)", Py_ssize_t{0}, Py_ssize_t{0}, Py_ssize_t{0});
    }

    bool is_bm25 = (std::strcmp(model_cstr, "bm25") == 0);
    if (!is_bm25 && std::strcmp(model_cstr, "tfidf") != 0) {
        PyErr_Format(PyExc_ValueError, "Invalid model '%s'; expected 'bm25' or 'tfidf'", model_cstr);
        return nullptr;
    }

    BufferGuard dlens_buf;
    if (!dlens_buf.acquire(doc_lengths_obj, "doc_lengths")) {
        return nullptr;
    }
    const uint32_t* dlens = dlens_buf.data();
    const size_t n_dlens = dlens_buf.size();

    BufferGuard ts_buf;
    const uint32_t* tombstones = nullptr;
    size_t n_ts = 0;
    if (tombstones_obj != nullptr && tombstones_obj != Py_None) {
        if (!ts_buf.acquire(tombstones_obj, "tombstones")) {
            return nullptr;
        }
        tombstones = ts_buf.data();
        n_ts = ts_buf.size();
    }

    PyObject* seq = PySequence_Fast(terms_obj, "terms must be a sequence");
    if (seq == nullptr) return nullptr;
    const Py_ssize_t n_terms = PySequence_Fast_GET_SIZE(seq);

    // Keep owned TermCursor objects alive via pointers so sorting moves only 8-byte pointers.
    std::vector<std::unique_ptr<TermCursor>> storage;
    storage.reserve(static_cast<size_t>(n_terms));
    std::vector<TermCursor*> active;
    active.reserve(static_cast<size_t>(n_terms));

    const double nd = static_cast<double>(n_docs);
    for (Py_ssize_t i = 0; i < n_terms; ++i) {
        PyObject* item = PySequence_Fast_GET_ITEM(seq, i);
        PyObject* d_obj = nullptr;
        PyObject* t_obj = nullptr;
        double q_weight = 0.0;
        double ub = 0.0;
        long long df = 0;
        if (!PyArg_ParseTuple(item, "OOddL", &d_obj, &t_obj, &q_weight, &ub, &df)) {
            Py_DECREF(seq);
            return nullptr;
        }
        if (df <= 0 || ub <= 0.0) continue;

        auto cur = std::make_unique<TermCursor>();
        if (!cur->docs_buf.acquire(d_obj, "doc_ids") || !cur->tfs_buf.acquire(t_obj, "tfs")) {
            Py_DECREF(seq);
            return nullptr;
        }
        if (cur->docs_buf.size() != cur->tfs_buf.size()) {
            Py_DECREF(seq);
            PyErr_SetString(PyExc_ValueError, "doc_ids and tfs buffers must have identical length");
            return nullptr;
        }
        cur->doc_ids = cur->docs_buf.data();
        cur->tfs = cur->tfs_buf.data();
        cur->len = cur->docs_buf.size();
        cur->q_weight = q_weight;
        cur->upper_bound = ub;
        cur->df = df;
        const double dfd = static_cast<double>(df);
        cur->idf = is_bm25 ? std::log(1.0 + (nd - dfd + 0.5) / (dfd + 0.5))
                           : std::log(1.0 + nd / dfd);
        cur->skip_deleted(tombstones, n_ts);
        cur->sync_doc();
        if (cur->cur_doc == NO_MORE_DOCS) continue;

        active.push_back(cur.get());
        storage.push_back(std::move(cur));
    }
    Py_DECREF(seq);

    if (active.empty()) {
        return Py_BuildValue("([]nnn)", Py_ssize_t{0}, Py_ssize_t{0}, Py_ssize_t{0});
    }

    const double safe_avgdl = (avgdl > 0.0) ? avgdl : 1.0;
    const double one_minus_b = 1.0 - b;
    const double k1_p1 = k1 + 1.0;
    const size_t k_usize = static_cast<size_t>(k);

    std::vector<HeapEntry> heap;
    heap.reserve(k_usize + 1);
    HeapEntry cmp{};
    ExactSum fsum;
    ExactSum ub_sum;

    int64_t docs_scored = 0;
    int64_t skip_calls = 0;
    int64_t pivot_iters = 0;
    std::vector<TermCursor*> matched;
    matched.reserve(active.size());

    while (!active.empty()) {
        ++pivot_iters;
        // Insertion sort is faster than std::sort for small query cursor counts (typically 1..10).
        const size_t r = active.size();
        for (size_t i = 1; i < r; ++i) {
            TermCursor* key = active[i];
            size_t j = i;
            while (j > 0 && active[j - 1]->cur_doc > key->cur_doc) {
                active[j] = active[j - 1];
                --j;
            }
            active[j] = key;
        }

        size_t pivot_idx = 0;
        if (heap.size() >= k_usize) {
            const double cutoff = heap[0].score - FLOAT_EPS;
            bool found = false;
            double running = 0.0;
            for (size_t i = 0; i < r; ++i) {
                running += active[i]->upper_bound;
                if (running >= cutoff - 1e-9) {
                    ub_sum.clear();
                    for (size_t j = 0; j <= i; ++j) ub_sum.add(active[j]->upper_bound);
                    if (ub_sum.value() >= cutoff) {
                        pivot_idx = i;
                        found = true;
                        break;
                    }
                }
            }
            if (!found) break;
        }

        const uint64_t pivot_doc = active[pivot_idx]->cur_doc;
        if (pivot_doc == NO_MORE_DOCS) break;

        if (active[0]->cur_doc == pivot_doc) {
            const uint32_t doc_len = (pivot_doc < n_dlens) ? dlens[pivot_doc] : 0;
            const double doc_len_ratio = static_cast<double>(doc_len) / safe_avgdl;
            fsum.clear();
            matched.clear();

            for (size_t i = 0; i < r; ++i) {
                TermCursor* cur = active[i];
                if (cur->cur_doc != pivot_doc) break;
                const uint32_t tf = cur->tfs[cur->idx];
                if (tf > 0) {
                    const double tfd = static_cast<double>(tf);
                    if (is_bm25) {
                        const double denom = tfd + k1 * (one_minus_b + b * doc_len_ratio);
                        fsum.add(cur->q_weight * (cur->idf * (tfd * k1_p1) / denom));
                    } else {
                        fsum.add(cur->q_weight * ((1.0 + std::log(tfd)) * cur->idf));
                    }
                }
                matched.push_back(cur);
            }

            const double score = fsum.value();
            ++docs_scored;

            if (heap.size() < k_usize) {
                heap.push_back(HeapEntry{score, pivot_doc});
                std::push_heap(heap.begin(), heap.end(), cmp);
            } else if (is_better(score, pivot_doc, heap[0])) {
                std::pop_heap(heap.begin(), heap.end(), cmp);
                heap.back() = HeapEntry{score, pivot_doc};
                std::push_heap(heap.begin(), heap.end(), cmp);
            }

            bool removed = false;
            for (TermCursor* cur : matched) {
                cur->advance_one(tombstones, n_ts);
                if (cur->cur_doc == NO_MORE_DOCS) removed = true;
            }
            if (removed) {
                size_t write = 0;
                for (size_t i = 0; i < r; ++i) {
                    if (active[i]->cur_doc != NO_MORE_DOCS) {
                        active[write++] = active[i];
                    }
                }
                active.resize(write);
            }
        } else {
            TermCursor* best = nullptr;
            for (size_t i = 0; i < pivot_idx; ++i) {
                TermCursor* c = active[i];
                if (c->cur_doc < pivot_doc) {
                    if (best == nullptr || c->df > best->df) {
                        best = c;
                    }
                }
            }
            best->skip_to(pivot_doc, tombstones, n_ts);
            ++skip_calls;
            if (best->cur_doc == NO_MORE_DOCS) {
                size_t write = 0;
                for (size_t i = 0; i < r; ++i) {
                    if (active[i]->cur_doc != NO_MORE_DOCS) {
                        active[write++] = active[i];
                    }
                }
                active.resize(write);
            }
        }
    }

    std::sort(heap.begin(), heap.end(), cmp);
    PyObject* results = PyList_New(static_cast<Py_ssize_t>(heap.size()));
    if (results == nullptr) return nullptr;
    for (size_t i = 0; i < heap.size(); ++i) {
        PyObject* tup = Py_BuildValue("(Kd)", static_cast<unsigned long long>(heap[i].doc_id), heap[i].score);
        if (tup == nullptr) {
            Py_DECREF(results);
            return nullptr;
        }
        PyList_SET_ITEM(results, static_cast<Py_ssize_t>(i), tup);
    }

    return Py_BuildValue("(NLLL)", results, static_cast<long long>(docs_scored),
                         static_cast<long long>(skip_calls), static_cast<long long>(pivot_iters));
}

static PyObject* py_rank_candidates(PyObject* /*self*/, PyObject* args) {
    PyObject* doc_ids_obj = nullptr;
    PyObject* terms_obj = nullptr;
    PyObject* doc_lengths_obj = nullptr;
    Py_ssize_t n_docs = 0;
    double avgdl = 0.0;
    Py_ssize_t k = 10;
    const char* model_cstr = "bm25";
    double k1 = 1.2;
    double b = 0.75;
    PyObject* tombstones_obj = Py_None;

    if (!PyArg_ParseTuple(
            args,
            "OOOndnsdd|O",
            &doc_ids_obj,
            &terms_obj,
            &doc_lengths_obj,
            &n_docs,
            &avgdl,
            &k,
            &model_cstr,
            &k1,
            &b,
            &tombstones_obj)) {
        return nullptr;
    }
    if (k <= 0 || n_docs <= 0) {
        return PyList_New(0);
    }

    bool is_bm25 = (std::strcmp(model_cstr, "bm25") == 0);
    if (!is_bm25 && std::strcmp(model_cstr, "tfidf") != 0) {
        PyErr_Format(PyExc_ValueError, "Invalid model '%s'; expected 'bm25' or 'tfidf'", model_cstr);
        return nullptr;
    }

    BufferGuard dlens_buf;
    if (!dlens_buf.acquire(doc_lengths_obj, "doc_lengths")) {
        return nullptr;
    }
    const uint32_t* dlens = dlens_buf.data();
    const size_t n_dlens = dlens_buf.size();

    BufferGuard ts_buf;
    const uint32_t* tombstones = nullptr;
    size_t n_ts = 0;
    if (tombstones_obj != nullptr && tombstones_obj != Py_None) {
        if (!ts_buf.acquire(tombstones_obj, "tombstones")) {
            return nullptr;
        }
        tombstones = ts_buf.data();
        n_ts = ts_buf.size();
    }

    PyObject* doc_seq = PySequence_Fast(doc_ids_obj, "doc_ids must be a sequence");
    if (doc_seq == nullptr) return nullptr;
    const Py_ssize_t n_cands = PySequence_Fast_GET_SIZE(doc_seq);
    if (n_cands == 0) {
        Py_DECREF(doc_seq);
        return PyList_New(0);
    }

    PyObject* terms_seq = PySequence_Fast(terms_obj, "terms must be a sequence");
    if (terms_seq == nullptr) {
        Py_DECREF(doc_seq);
        return nullptr;
    }
    const Py_ssize_t n_terms = PySequence_Fast_GET_SIZE(terms_seq);

    std::vector<std::unique_ptr<TermCursor>> storage;
    storage.reserve(static_cast<size_t>(n_terms));
    std::vector<TermCursor*> cursors;
    cursors.reserve(static_cast<size_t>(n_terms));

    const double nd = static_cast<double>(n_docs);
    for (Py_ssize_t i = 0; i < n_terms; ++i) {
        PyObject* item = PySequence_Fast_GET_ITEM(terms_seq, i);
        PyObject* d_obj = nullptr;
        PyObject* t_obj = nullptr;
        double q_weight = 0.0;
        long long df = 0;
        if (!PyArg_ParseTuple(item, "OOdL", &d_obj, &t_obj, &q_weight, &df)) {
            Py_DECREF(terms_seq);
            Py_DECREF(doc_seq);
            return nullptr;
        }
        if (df <= 0 || q_weight <= 0.0) continue;

        auto cur = std::make_unique<TermCursor>();
        if (!cur->docs_buf.acquire(d_obj, "doc_ids") || !cur->tfs_buf.acquire(t_obj, "tfs")) {
            Py_DECREF(terms_seq);
            Py_DECREF(doc_seq);
            return nullptr;
        }
        if (cur->docs_buf.size() != cur->tfs_buf.size()) {
            Py_DECREF(terms_seq);
            Py_DECREF(doc_seq);
            PyErr_SetString(PyExc_ValueError, "doc_ids and tfs buffers must have identical length");
            return nullptr;
        }
        cur->doc_ids = cur->docs_buf.data();
        cur->tfs = cur->tfs_buf.data();
        cur->len = cur->docs_buf.size();
        cur->q_weight = q_weight;
        cur->df = df;
        const double dfd = static_cast<double>(df);
        cur->idf = is_bm25 ? std::log(1.0 + (nd - dfd + 0.5) / (dfd + 0.5))
                           : std::log(1.0 + nd / dfd);
        cur->skip_deleted(tombstones, n_ts);
        cur->sync_doc();
        if (cur->cur_doc == NO_MORE_DOCS) continue;

        cursors.push_back(cur.get());
        storage.push_back(std::move(cur));
    }
    Py_DECREF(terms_seq);

    const double safe_avgdl = (avgdl > 0.0) ? avgdl : 1.0;
    const double one_minus_b = 1.0 - b;
    const double k1_p1 = k1 + 1.0;
    const size_t k_usize = static_cast<size_t>(k);

    std::vector<HeapEntry> heap;
    heap.reserve(k_usize + 1);
    HeapEntry cmp{};
    ExactSum fsum;
    uint64_t prev_doc = 0;

    for (Py_ssize_t i = 0; i < n_cands; ++i) {
        PyObject* item = PySequence_Fast_GET_ITEM(doc_seq, i);
        unsigned long long raw_id = PyLong_AsUnsignedLongLong(item);
        if (raw_id == static_cast<unsigned long long>(-1) && PyErr_Occurred()) {
            Py_DECREF(doc_seq);
            return nullptr;
        }
        const uint64_t doc_id = static_cast<uint64_t>(raw_id);
        if (i > 0 && doc_id < prev_doc) {
            Py_DECREF(doc_seq);
            PyErr_SetString(PyExc_ValueError, "doc_ids must be sorted in non-decreasing order");
            return nullptr;
        }
        prev_doc = doc_id;

        if (cursors.empty() && heap.size() >= k_usize && !is_better(0.0, doc_id, heap[0])) {
            break;
        }

        double score = 0.0;
        if (!cursors.empty()) {
            const uint32_t doc_len = (doc_id < n_dlens) ? dlens[doc_id] : 0;
            const double doc_len_ratio = static_cast<double>(doc_len) / safe_avgdl;
            fsum.clear();
            bool any_exhausted = false;

            for (TermCursor* cur : cursors) {
                if (cur->cur_doc < doc_id) {
                    cur->skip_to(doc_id, tombstones, n_ts);
                }
                if (cur->cur_doc == doc_id) {
                    const uint32_t tf = cur->tfs[cur->idx];
                    if (tf > 0) {
                        const double tfd = static_cast<double>(tf);
                        double w = 0.0;
                        if (is_bm25) {
                            const double denom = tfd + k1 * (one_minus_b + b * doc_len_ratio);
                            w = cur->q_weight * (cur->idf * (tfd * k1_p1) / denom);
                        } else {
                            w = cur->q_weight * ((1.0 + std::log(tfd)) * cur->idf);
                        }
                        if (w > 0.0) {
                            fsum.add(w);
                        }
                    }
                }
                if (cur->cur_doc == NO_MORE_DOCS) {
                    any_exhausted = true;
                }
            }
            if (any_exhausted) {
                size_t write = 0;
                for (size_t j = 0; j < cursors.size(); ++j) {
                    if (cursors[j]->cur_doc != NO_MORE_DOCS) {
                        cursors[write++] = cursors[j];
                    }
                }
                cursors.resize(write);
            }
            score = fsum.value();
        }

        if (heap.size() < k_usize) {
            heap.push_back(HeapEntry{score, doc_id});
            std::push_heap(heap.begin(), heap.end(), cmp);
        } else if (is_better(score, doc_id, heap[0])) {
            std::pop_heap(heap.begin(), heap.end(), cmp);
            heap.back() = HeapEntry{score, doc_id};
            std::push_heap(heap.begin(), heap.end(), cmp);
        }
    }
    Py_DECREF(doc_seq);

    std::sort(heap.begin(), heap.end(), cmp);
    PyObject* results = PyList_New(static_cast<Py_ssize_t>(heap.size()));
    if (results == nullptr) return nullptr;
    for (size_t i = 0; i < heap.size(); ++i) {
        PyObject* tup = Py_BuildValue("(Kd)", static_cast<unsigned long long>(heap[i].doc_id), heap[i].score);
        if (tup == nullptr) {
            Py_DECREF(results);
            return nullptr;
        }
        PyList_SET_ITEM(results, static_cast<Py_ssize_t>(i), tup);
    }
    return results;
}

static PyMethodDef WandMethods[] = {
    {"wand_search", py_wand_search, METH_VARARGS,
     "Execute zero-copy C++17 WAND top-k search with exact Shewchuk fsum."},
    {"rank_candidates", py_rank_candidates, METH_VARARGS,
     "Score sorted candidate doc_ids with BM25/TF-IDF using zero-copy buffers and exact Shewchuk fsum."},
    {nullptr, nullptr, 0, nullptr},
};

static struct PyModuleDef WandModule = {
    PyModuleDef_HEAD_INIT,
    "_wand_cpp",
    "C++17 accelerated WAND top-k core for ViSearch.",
    -1,
    WandMethods,
    nullptr,
    nullptr,
    nullptr,
    nullptr,
};

}  // namespace

PyMODINIT_FUNC PyInit__wand_cpp(void) {
    return PyModule_Create(&WandModule);
}
