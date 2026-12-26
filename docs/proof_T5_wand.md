# Chứng minh T5: Tính đúng đắn của thuật toán WAND (Weak AND)

Tài liệu này trình bày chứng minh chặt chẽ (kèm mã LaTeX sẵn sàng ghép vào báo cáo khoa học của nhóm ViSearch) cho **bất biến WAND** trong `vn_ranker/wand.py` và `vn_ranker/scoring.py`.

---

## 1. Định nghĩa và ký hiệu

Xét tập tài liệu đang hoạt động $D = \{0, 1, \dots, N-1\}$ (đã loại tombstone) và truy vấn gồm các từ khóa phân biệt $Q = \{t_1, t_2, \dots, t_m\}$ kèm trọng số truy vấn $q_t > 0$ (ví dụ số lần xuất hiện của từ $t$ trong câu truy vấn).

- **Danh sách đăng (posting list):** $I(t) \subseteq D$ được sắp xếp **tăng dần** theo `doc_id`.
- **Trọng số thành phần:** $w(t, d) \ge 0$ với mọi $d \in I(t)$ (và quy ước $w(t, d) = 0$ nếu $d \notin I(t)$).
- **Tổng điểm xếp hạng:**
  $$S(d) = \sum_{t \in Q} q_t \cdot w(t, d)$$
- **Cận trên từng từ (upper bound):** được tính sẵn lúc lập chỉ mục:
  $$U_t = \max_{d \in I(t)} w(t, d), \qquad \widehat{U}_t = q_t \cdot U_t$$
- **Quan hệ thứ tự toàn phần có phá hòa cố định ($\succ$):** với mọi $d_1, d_2 \in D$,
  $$d_1 \succ d_2 \iff \big(S(d_1) > S(d_2)\big) \lor \big(S(d_1) = S(d_2) \land d_1 < d_2\big)$$
  (ưu tiên điểm cao hơn; nếu hòa điểm thì ưu tiên `doc_id` nhỏ hơn).
- **Min-heap kích thước $k$:** Lưu các cặp $(S(d), -d)$, nên phần tử nhỏ nhất ở đỉnh heap có ngưỡng điểm $\theta = \min_{d \in H} S(d)$ (chính là tài liệu tệ nhất hiện tại trong top-$k$ theo thứ tự $\succ$).

---

## 2. Bổ đề 1: Tính không âm của trọng số BM25 (Lucene) và TF-IDF

Trong ViSearch:
- **BM25 chuẩn Lucene** ($k_1 > 0, b \in [0, 1]$):
  $$\operatorname{IDF}_{\text{BM25}}(t) = \ln\!\left(1 + \frac{N - df_t + 0.5}{df_t + 0.5}\right) > 0 \quad (\forall\, 1 \le df_t \le N)$$
  $$w_{\text{BM25}}(t, d) = \operatorname{IDF}_{\text{BM25}}(t) \cdot \frac{tf_{t,d}(k_1 + 1)}{tf_{t,d} + k_1\!\left(1 - b + b\frac{|d|}{\text{avgdl}}\right)} \ge 0$$
- **TF-IDF co giãn log:**
  $$w_{\text{TF-IDF}}(t, d) = (1 + \ln tf_{t,d}) \cdot \ln\!\left(1 + \frac{N}{df_t}\right) \ge 0$$

Do đó với mọi $t \in Q$ và $d \in D$, luôn có $0 \le q_t w(t, d) \le \widehat{U}_t$.

*(Lưu ý: Nếu dùng công thức BM25 cổ điển $\ln\frac{N-df+0.5}{df+0.5}$ thì khi $df > N/2$, $\operatorname{IDF} < 0$ làm phá vỡ điều kiện không âm và bất biến WAND. Công thức Lucene $\ln(1+\dots)$ khắc phục triệt để đồng thời khớp 100% với Pyserini/Lucene ở tiêu chí N4.)*

---

## 3. Định lý T5: Bất biến vòng lặp và tính đúng đắn của WAND

**Phát biểu:** Gọi $H^*$ là tập top-$k$ chính xác của truy vấn $Q$ theo thứ tự $\succ$. Tại mọi vòng lặp của thuật toán WAND, sau khi sắp xếp lại các con trỏ chưa kết thúc theo `doc()` hiện tại:
$$\text{doc}(t_0) \le \text{doc}(t_1) \le \dots \le \text{doc}(t_{r-1})$$
và gọi $c$ là `doc_id` nhỏ nhất chưa bị loại ở đầu vòng lặp (tức là mọi tài liệu $d < c$ đã được xem xét hoặc chứng minh an toàn).

Nếu heap đã đầy ($|H| = k$) và ta chọn **chỉ số trụ (pivot)** $p$ nhỏ nhất sao cho:
$$\sum_{i=0}^{p} \widehat{U}_{t_i} \ge \theta$$
(nếu $\sum_{i=0}^{r-1} \widehat{U}_{t_i} < \theta$, thuật toán dừng sớm), khi đó **mọi tài liệu $d$ thỏa $d < \text{doc}(t_p)$ (và chưa được chấm điểm đầy đủ) đều không thể lọt vào $H^*$**.

### Chứng minh

**Bước 1 — Chặn trên tổng điểm của tài liệu $d < \text{doc}(t_p)$:**
Xét bất kỳ tài liệu $d \in D$ chưa được chấm điểm và thỏa $d < \text{doc}(t_p)$.
Vì dãy con trỏ đã được sắp tăng dần theo `doc()`:
$$\forall\, j \ge p: \quad \text{doc}(t_j) \ge \text{doc}(t_p) > d$$
Do mỗi con trỏ $t_j$ duyệt posting list tăng dần và chỉ tiến về phía trước mà không bỏ qua tài liệu nào $\ge \text{doc}(t_j)$ chưa xử lý, nên $d$ **không nằm trong phần còn lại** của $I(t_j)$ với mọi $j \ge p$ (tức $w(t_j, d) = 0$).

Kết hợp với Bổ đề 1 ($0 \le q_{t_i} w(t_i, d) \le \widehat{U}_{t_i}$), ta có:
$$S(d) = \sum_{i=0}^{r-1} q_{t_i} w(t_i, d) = \sum_{i=0}^{p-1} q_{t_i} w(t_i, d) \le \sum_{i=0}^{p-1} \widehat{U}_{t_i}$$

**Bước 2 — So sánh với ngưỡng $\theta$ của min-heap:**
Do $p$ là chỉ số **nhỏ nhất** thỏa mãn $\sum_{i=0}^{p} \widehat{U}_{t_i} \ge \theta$, ta suy ra:
- Nếu $p = 0$: tập $\{0, \dots, p-1\}$ rỗng nên $S(d) = 0 < \theta$ (vì $d$ không chứa từ nào còn hoạt động; nếu $\theta = 0$ thì cũng không có tài liệu dương nào).
- Nếu $p \ge 1$:
  $$\sum_{i=0}^{p-1} \widehat{U}_{t_i} < \theta$$

Kết hợp Bước 1 và Bước 2:
$$S(d) \le \sum_{i=0}^{p-1} \widehat{U}_{t_i} < \theta$$

*(Lưu ý xử lý phá hòa: Dùng bất đẳng thức yếu $\ge \theta$ khi chọn pivot giúp bảo đảm bất đẳng thức **nghiêm ngặt** $S(d) < \theta$ cho mọi tài liệu trước pivot. Vì thế kể cả trường hợp có tài liệu $d$ bằng đúng $\theta$ nhưng có `doc_id` nhỏ hơn đỉnh heap, tài liệu đó vẫn không bị cắt tỉa!)*

**Bước 3 — Bất biến vòng lặp:**
- **Khởi tạo:** $H = \emptyset$, mọi tài liệu trong $D$ đều nằm sau vị trí ban đầu của các con trỏ $\implies$ bất biến đúng tầm thường.
- **Duy trì:**
  - *Trường hợp A* ($\text{doc}(t_0) = \text{doc}(t_p) = d^*$): Mọi từ $t_i$ còn hoạt động chứa $d^*$ đều đang đứng tại $d^*$. Thuật toán tính **chính xác** $S(d^*)$, cập nhật heap $H$ theo đúng thứ tự $\succ$ (qua khóa `(score, -doc_id)`), rồi gọi `next()` trên các con trỏ khớp $d^*$.
  - *Trường hợp B* ($\text{doc}(t_0) < \text{doc}(t_p)$): Chọn một con trỏ $t_j$ với $j < p$ và $\text{doc}(t_j) < \text{doc}(t_p)$, gọi `skip_to(doc(t_p))`. Mọi tài liệu bị bỏ qua nằm chặt trong khoảng $[\text{doc}(t_j), \text{doc}(t_p))$, nên theo Bước 1–2 đều có $S(d) < \theta$ và chắc chắn không thể thay đổi $H^*$.
  - *Dừng sớm* ($\sum_{i=0}^{r-1} \widehat{U}_{t_i} < \theta$): Với mọi tài liệu còn lại $d$, $S(d) \le \sum_{i=0}^{r-1} \widehat{U}_{t_i} < \theta$, do đó không còn tài liệu nào có thể vào $H^*$.
- **Kết thúc:** Mỗi vòng lặp tiến ít nhất một con trỏ lên ít nhất 1 đơn vị (`next()` hoặc `skip_to()` với đích lớn hơn `doc()` hiện tại), và tổng kích thước các posting list hữu hạn ($\sum_{t \in Q} |I(t)| < \infty$), nên thuật toán **luôn kết thúc**. Khi kết thúc, $H = H^*$ chính xác cả về tập tài liệu lẫn thứ tự xếp hạng. $\blacksquare$

---

## 4. Lưu ý thực thi số thực dấu phẩy động (IEEE 754)

Trong thực tế cài đặt trên máy tính:
1. WAND có thể cộng $q_t w(t, d)$ theo thứ tự khác với bản vét cạn, gây sai khác $10^{-16}$ ở các tài liệu hòa điểm. ViSearch giải quyết bằng `math.fsum(...)` (phép cộng chính xác Shewchuk độc lập thứ tự).
2. Khi so sánh chọn pivot, `vn_ranker/wand.py` dùng biên an toàn nhỏ $\varepsilon = 10^{-12}$:
   $$\sum_{i=0}^{p} \widehat{U}_{t_i} \ge \theta - \varepsilon$$
   đảm bảo không bao giờ cắt tỉa nhầm do làm tròn số thực, và được kiểm chứng thực nghiệm trên 1.000 truy vấn ngẫu nhiên (`tests/test_wand_1000.py` — tiêu chí N2).

---

## 5. Đoạn LaTeX rút gọn cho báo cáo

```latex
\begin{theorem}[Tính đúng đắn của thuật toán WAND (T5)]
Giả sử $w(t, d) \ge 0$ và $U_t = \max_{d \in I(t)} w(t, d)$ với mọi $t \in Q$.
Tại mỗi bước lặp, sắp xếp các con trỏ chưa kết thúc sao cho
$\mathrm{doc}(t_0) \le \dots \le \mathrm{doc}(t_{r-1})$.
Khi min-heap kích thước $k$ đã đầy với ngưỡng $\theta$, chọn chỉ số pivot $p$ nhỏ nhất sao cho
$\sum_{i=0}^{p} q_{t_i} U_{t_i} \ge \theta$.
Khi đó mọi tài liệu chưa xét có $d < \mathrm{doc}(t_p)$ đều thỏa mãn
$S(d) \le \sum_{i=0}^{p-1} q_{t_i} U_{t_i} < \theta$,
nên không thể thay đổi tập top-$k$ chính xác (kể cả khi áp dụng quy tắc phá hòa ưu tiên \texttt{doc\_id} nhỏ hơn).
\end{theorem}
\begin{proof}
Do dãy con trỏ được sắp tăng dần, mọi $j \ge p$ đều có $\mathrm{doc}(t_j) \ge \mathrm{doc}(t_p) > d$,
nên $w(t_j, d) = 0$. Kết hợp tính không âm $0 \le q_{t_i} w(t_i, d) \le q_{t_i} U_{t_i}$ và tính cực tiểu của $p$,
ta thu được $S(d) = \sum_{i=0}^{p-1} q_{t_i} w(t_i, d) \le \sum_{i=0}^{p-1} q_{t_i} U_{t_i} < \theta$.
Mọi thao tác \texttt{skip\_to}$(\mathrm{doc}(t_p))$ chỉ bỏ qua các tài liệu nhỏ hơn $\mathrm{doc}(t_p)$,
do đó bảo toàn bất biến $H$ chứa đúng top-$k$ của các tài liệu đã xét.
Vì mỗi vòng lặp tiến ít nhất một con trỏ trên posting list hữu hạn nên thuật toán luôn kết thúc với $H = H^*$.
\end{proof}
```

---

## 6. Kiểm chứng hình thức bằng Lean 4 (Yêu cầu M6)

Chứng minh Định lý T5 đã được hình thức hóa hoàn chỉnh trong [`proofs/ViSearchT5Wand.lean`](../proofs/ViSearchT5Wand.lean) (Lean 4 thuần, không dùng thư viện ngoài, không dùng `sorry`, kiểm chứng tự động qua [`.github/workflows/lean-ci.yml`](../.github/workflows/lean-ci.yml)).

### Mô hình hóa và các định lý đã chứng minh

Trọng số không âm $q_t \cdot w(t, d)$ (dương trên các posting hiện diện theo Bổ đề 1 đối với BM25 Lucene và TF-IDF) được mô hình hóa trên `Nat` (tương đương biểu diễn điểm cố định chính xác):

| Định lý trong `proofs/ViSearchT5Wand.lean` | Ý nghĩa toán học |
| :--- | :--- |
| `better_irrefl`, `better_asymm`, `better_trans`, `better_of_not_better_ne` | Quan hệ phá hòa cố định $\succ$ (`score` giảm dần, `docId` tăng dần) là thứ tự toàn phần chặt trên các `docId` phân biệt. |
| `wand_pruning_safe` & `wand_pruning_cannot_beat` (**T5.1**) | Khi con trỏ đã sắp xếp theo `curDoc` và `findPivot θ cs = some (pref, piv, suff)` với $\theta > 0$, mọi tài liệu $d < \mathrm{doc}(t_p)$ đều thỏa $S(d) \le \sum_{i < p} \widehat{U}_i < \theta$ nên không thể đánh bại bất kỳ phần tử nào trong top-$k$ hiện tại (kể cả khi $d < h.\mathrm{docId}$). |
| `wand_early_stop_safe` (**T5.2**) | Khi `findPivot θ cs = none` ($\sum \widehat{U}_i < \theta$ với $\theta > 0$), mọi tài liệu còn lại đều có $S(d) < \theta$, dừng sớm an toàn. |
| `evalAtPivot_score_eq`, `evalAtPivot_all_gt`, `evalAtPivot_preserves_future` (**T5.3**) | Phép chấm điểm dừng sớm tại `pivDoc` khớp tuyệt đối `totalScore cs pivDoc`, đẩy toàn bộ con trỏ khớp vượt quá `pivDoc` và giữ nguyên điểm các tài liệu $d > \mathrm{pivDoc}$. |
| `skip_any_prefix_cursor_safe` (**T5.4**) | Thao tác `skipTo` trên **bất kỳ** con trỏ nào thuộc tiền tố trước pivot có `curDoc < piv.curDoc` (bao gồm chiến lược chọn con trỏ có `df` lớn nhất trong `vn_ranker/wand.py`) đều bảo toàn tính hợp lệ, bảo toàn điểm mọi $d \ge \mathrm{piv.curDoc}$ và làm giảm ngặt tổng số posting còn lại. |
| `wandSearch_isExactTopK` & `isExactTopK_unique` (**T5.5a**) | Vòng lặp `wandLoop` luôn dừng theo đại lượng giảm ngặt `totalPostings cs` và bảo toàn bất biến `WandInv` (bao gồm cả trường hợp tài liệu từng bị cắt tỉa một phần ở từ khác sau đó xuất hiện lại: điểm hiện tại $\le S_0(d) < \theta$ nên bị min-heap từ chối), cho ra tập top-$k$ duy nhất. |
| `wandSearch_eq_exhaustive` (**T5.5**) | Với mọi truy vấn hợp lệ `cs0` và mọi $k > 0$, `wandSearch k cs0 = exhaustiveSearch k cs0` (trùng khớp tuyệt đối với tìm kiếm vét cạn cả tập tài liệu, điểm số lẫn thứ tự phá hòa). |

Kiểm tra độc lập bằng dòng lệnh:

```bash
lean proofs/ViSearchT5Wand.lean
```
