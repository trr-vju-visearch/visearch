/-!
# ViSearch — Kiểm chứng hình thức Định lý T5 (WAND Dynamic Pruning) bằng Lean 4 (M6)
Đề tài 04: ViSearch – Máy tìm kiếm văn bản tiếng Việt với chỉ mục ngược
Phân hệ: Thành viên 3 (`vn_ranker/wand.py`, `docs/proof_T5_wand.md`)
Kiểm tra độc lập: `lean proofs/ViSearchT5Wand.lean`

Mô hình hóa trọng số không âm (dương trên các posting hiện diện theo Bổ đề 1 BM25 Lucene / TF-IDF)
trên `Nat` (tương đương biểu diễn điểm cố định không âm), chứng minh đầy đủ không dùng giả định ngoài:
1. Quan hệ thứ tự toàn phần có phá hòa cố định `better` (ưu tiên điểm cao hơn, hòa điểm ưu tiên `docId` nhỏ hơn).
2. Định lý T5.1 (`wand_pruning_safe`): An toàn cắt tỉa trước pivot (`sumUb pref < θ` ⇒ mọi `d < piv.curDoc` đều có `S(d) < θ`, không thể lọt vào top-k kể cả khi phá hòa `docId` nhỏ hơn).
3. Định lý T5.2 (`wand_early_stop_safe`): An toàn dừng sớm khi `sumUb cs < θ`.
4. Định lý T5.3 (`evalAtPivot_exact`): Tính chính xác phép chấm điểm dừng sớm tại `pivDoc` và bảo toàn điểm các tài liệu tương lai `d > pivDoc`.
5. Định lý T5.4 (`skip_any_prefix_cursor_safe`): An toàn bỏ qua (`skipTo`) cho bất kỳ con trỏ nào thuộc tiền tố trước pivot (bao gồm chiến lược chọn con trỏ có `df` lớn nhất trong `vn_ranker/wand.py`).
6. Định lý T5.5 (`wandSearch_eq_exhaustive`): Thuật toán WAND luôn dừng và trả về danh sách top-k trùng khớp tuyệt đối với tìm kiếm vét cạn `exhaustiveSearch`.
-/

namespace ViSearch.T5

/-! ## Phần 1: Kiểu dữ liệu cơ bản và quan hệ thứ tự phá hòa cố định -/

/-- Một mục đăng `(docId, weight)` đã nhân trọng số truy vấn `q_t`. -/
abbrev Posting := Nat × Nat

/-- Con trỏ posting list đang hoạt động (không rỗng), tương ứng `_TermCursor` trong `vn_ranker/wand.py`. -/
structure ActiveCursor where
  ub     : Nat
  curDoc : Nat
  curW   : Nat
  tail   : List Posting
  deriving Repr, DecidableEq

/-- Tài liệu đã chấm điểm `(docId, score)`, tương ứng `ScoredDoc` trong `vn_ranker/wand.py`. -/
structure ScoredDoc where
  docId : Nat
  score : Nat
  deriving Repr, DecidableEq

/-- Danh sách posting còn lại của một con trỏ đang hoạt động. -/
def ActiveCursor.toPostings (c : ActiveCursor) : List Posting :=
  (c.curDoc, c.curW) :: c.tail

/-- Số lượng posting còn lại của một con trỏ (luôn `≥ 1`). -/
def ActiveCursor.numPostings (c : ActiveCursor) : Nat :=
  1 + c.tail.length

/--
Quan hệ xếp hạng `a ≻ b` (`better a b`):
ưu tiên điểm cao hơn; nếu hòa điểm thì ưu tiên `docId` nhỏ hơn.
-/
abbrev better (a b : ScoredDoc) : Prop :=
  b.score < a.score ∨ (a.score = b.score ∧ a.docId < b.docId)

theorem better_irrefl (a : ScoredDoc) : ¬ better a a := by
  intro h
  cases h with
  | inl hlt => omega
  | inr heq => omega

theorem better_asymm {a b : ScoredDoc} (hab : better a b) : ¬ better b a := by
  intro hba
  cases hab with
  | inl h1 =>
    cases hba with
    | inl h2 => omega
    | inr h2 => omega
  | inr h1 =>
    cases hba with
    | inl h2 => omega
    | inr h2 => omega

theorem better_trans {a b c : ScoredDoc} (hab : better a b) (hbc : better b c) : better a c := by
  cases hab with
  | inl h1 =>
    cases hbc with
    | inl h2 => exact Or.inl (by omega)
    | inr h2 => exact Or.inl (by omega)
  | inr h1 =>
    cases hbc with
    | inl h2 => exact Or.inl (by omega)
    | inr h2 => exact Or.inr ⟨by omega, by omega⟩

theorem better_of_not_better_ne {a b : ScoredDoc} (hne : a.docId ≠ b.docId)
    (hnb : ¬ better b a) : better a b := by
  by_cases hlt : b.score < a.score
  · exact Or.inl hlt
  · by_cases hgt : a.score < b.score
    · exact False.elim (hnb (Or.inl hgt))
    · have heq : a.score = b.score := by omega
      by_cases hd : a.docId < b.docId
      · exact Or.inr ⟨heq, hd⟩
      · exact False.elim (hnb (Or.inr ⟨heq.symm, by omega⟩))

theorem better_of_score_lt {a b : ScoredDoc} (hlt : b.score < a.score) : better a b :=
  Or.inl hlt

theorem better_mono_right {h : ScoredDoc} {d s1 s2 : Nat}
    (hb : better h ⟨d, s2⟩) (hle : s1 ≤ s2) : better h ⟨d, s1⟩ := by
  simp only [better] at hb ⊢
  cases hb with
  | inl hlt => exact Or.inl (by omega)
  | inr heq =>
    by_cases hstrict : s1 < s2
    · exact Or.inl (by omega)
    · exact Or.inr ⟨by omega, heq.2⟩

theorem better_score_ge {a b : ScoredDoc} (hab : better a b) : b.score ≤ a.score := by
  cases hab with
  | inl hlt => omega
  | inr heq => omega

/-! ## Phần 2: Tính hợp lệ của posting list, trọng số `weightAt` và phép nhảy `skipTo` -/

/-- Posting list tăng ngặt theo `docId`. -/
def StrictlySorted : List Posting → Prop
  | [] => True
  | (d, _) :: rest => (∀ p ∈ rest, d < p.1) ∧ StrictlySorted rest

/-- Mọi posting hiện diện đều có trọng số dương (theo Bổ đề 1: Lucene BM25 / TF-IDF, `tf ≥ 1`). -/
def AllPositive : List Posting → Prop
  | [] => True
  | (_, w) :: rest => 0 < w ∧ AllPositive rest

/-- Mọi trọng số trong posting list đều không vượt quá cận trên `ub`. -/
def AllBounded (ub : Nat) : List Posting → Prop
  | [] => True
  | (_, w) :: rest => w ≤ ub ∧ AllBounded ub rest

/-- Điều kiện hợp lệ của một con trỏ đang hoạt động. -/
def CursorValid (c : ActiveCursor) : Prop :=
  StrictlySorted c.toPostings ∧ AllPositive c.toPostings ∧ AllBounded c.ub c.toPostings

/-- Mọi con trỏ trong danh sách đều hợp lệ. -/
def AllValid : List ActiveCursor → Prop
  | [] => True
  | c :: rs => CursorValid c ∧ AllValid rs

theorem allValid_iff {cs : List ActiveCursor} :
    AllValid cs ↔ ∀ c ∈ cs, CursorValid c := by
  induction cs with
  | nil =>
    constructor
    · intro _ _ h; cases h
    · intro _; trivial
  | cons c rs ih =>
    constructor
    · intro hv x hx
      cases List.mem_cons.mp hx with
      | inl heq => rw [heq]; exact hv.1
      | inr hmem => exact ih.mp hv.2 x hmem
    · intro hall
      refine ⟨hall c (List.mem_cons.mpr (Or.inl rfl)), ?_⟩
      exact ih.mpr (fun x hx => hall x (List.mem_cons.mpr (Or.inr hx)))

theorem allValid_append {xs ys : List ActiveCursor} :
    AllValid (xs ++ ys) ↔ AllValid xs ∧ AllValid ys := by
  rw [allValid_iff, allValid_iff, allValid_iff]
  constructor
  · intro h
    exact ⟨fun c hc => h c (List.mem_append.mpr (Or.inl hc)),
           fun c hc => h c (List.mem_append.mpr (Or.inr hc))⟩
  · intro ⟨hx, hy⟩ c hc
    cases List.mem_append.mp hc with
    | inl h => exact hx c h
    | inr h => exact hy c h

/-- Trọng số đóng góp `q_t · w(t, d)` của một posting list tại tài liệu `d` (`0` nếu `d` không có mặt). -/
def weightAt (d : Nat) : List Posting → Nat
  | [] => 0
  | (doc, w) :: rest => if doc = d then w else weightAt d rest

theorem weightAt_cons (d doc w : Nat) (rest : List Posting) :
    weightAt d ((doc, w) :: rest) = if doc = d then w else weightAt d rest := rfl

theorem weightAt_eq_zero_of_all_gt (d : Nat) :
    ∀ ps : List Posting, (∀ p ∈ ps, d < p.1) → weightAt d ps = 0
  | [], _ => rfl
  | (doc, w) :: rest, h => by
    have hlt : d < doc := h (doc, w) (List.mem_cons.mpr (Or.inl rfl))
    rw [weightAt_cons]
    split
    · omega
    · exact weightAt_eq_zero_of_all_gt d rest (fun p hp => h p (List.mem_cons.mpr (Or.inr hp)))

theorem weightAt_eq_zero_of_lt_head {d doc w : Nat} {rest : List Posting}
    (h : d < doc) (hs : StrictlySorted ((doc, w) :: rest)) :
    weightAt d ((doc, w) :: rest) = 0 := by
  apply weightAt_eq_zero_of_all_gt
  intro p hp
  cases List.mem_cons.mp hp with
  | inl heq => rw [heq]; exact h
  | inr hmem =>
    have hgt : doc < p.1 := hs.1 p hmem
    omega

theorem weightAt_le_ub (d ub : Nat) :
    ∀ ps : List Posting, AllBounded ub ps → weightAt d ps ≤ ub
  | [], _ => Nat.zero_le ub
  | (_, _) :: rest, hb => by
    unfold weightAt
    split
    · exact hb.1
    · exact weightAt_le_ub d ub rest hb.2

/-- Phép nhảy `skipTo target`: bỏ qua mọi posting có `docId < target`. -/
def skipTo (target : Nat) : List Posting → List Posting
  | [] => []
  | (d, w) :: rest => if d < target then skipTo target rest else (d, w) :: rest

theorem skipTo_cons (target d w : Nat) (rest : List Posting) :
    skipTo target ((d, w) :: rest) = if d < target then skipTo target rest else (d, w) :: rest := rfl

theorem skipTo_length_le (target : Nat) :
    ∀ ps : List Posting, (skipTo target ps).length ≤ ps.length
  | [] => Nat.le_refl 0
  | (_, _) :: rest => by
    unfold skipTo
    split
    · have h := skipTo_length_le target rest
      simp only [List.length_cons]
      omega
    · exact Nat.le_refl _

theorem skipTo_preserves_sorted (target : Nat) :
    ∀ ps : List Posting, StrictlySorted ps → StrictlySorted (skipTo target ps)
  | [], _ => trivial
  | (_, _) :: rest, hs => by
    unfold skipTo
    split
    · exact skipTo_preserves_sorted target rest hs.2
    · exact hs

theorem skipTo_preserves_positive (target : Nat) :
    ∀ ps : List Posting, AllPositive ps → AllPositive (skipTo target ps)
  | [], _ => trivial
  | (_, _) :: rest, hp => by
    unfold skipTo
    split
    · exact skipTo_preserves_positive target rest hp.2
    · exact hp

theorem skipTo_preserves_bounded (target ub : Nat) :
    ∀ ps : List Posting, AllBounded ub ps → AllBounded ub (skipTo target ps)
  | [], _ => trivial
  | (_, _) :: rest, hb => by
    unfold skipTo
    split
    · exact skipTo_preserves_bounded target ub rest hb.2
    · exact hb

theorem skipTo_head_ge (target d' w' : Nat) (rest' : List Posting) :
    ∀ ps : List Posting, skipTo target ps = (d', w') :: rest' → target ≤ d'
  | [], h => by cases h
  | (_, _) :: rest, h => by
    unfold skipTo at h
    split at h
    · exact skipTo_head_ge target d' w' rest' rest h
    · rename_i hge
      cases h
      omega

theorem weightAt_skipTo_eq (target d : Nat) (hle : target ≤ d) :
    ∀ ps : List Posting, weightAt d (skipTo target ps) = weightAt d ps
  | [] => rfl
  | (doc, w) :: rest => by
    rw [skipTo_cons]
    split
    · rename_i hlt
      rw [weightAt_skipTo_eq target d hle rest, weightAt_cons]
      split
      · omega
      · rfl
    · rfl

theorem weightAt_skipTo_le (target d : Nat) :
    ∀ ps : List Posting, StrictlySorted ps → weightAt d (skipTo target ps) ≤ weightAt d ps
  | [], _ => Nat.le_refl 0
  | (doc, w) :: rest, hs => by
    rw [skipTo_cons]
    split
    · rw [weightAt_cons]
      split
      · rename_i heq
        have hih := weightAt_skipTo_le target d rest hs.2
        have hzero : weightAt d rest = 0 := by
          apply weightAt_eq_zero_of_all_gt
          intro p hp
          have hgt := hs.1 p hp
          omega
        omega
      · exact weightAt_skipTo_le target d rest hs.2
    · exact Nat.le_refl _

/-! ## Phần 3: Tổng điểm `totalScore`, tổng cận trên `sumUb`, sắp xếp con trỏ và tìm pivot -/

/-- Tổng điểm của tài liệu `d` trên danh sách con trỏ còn lại `cs`. -/
def totalScore (cs : List ActiveCursor) (d : Nat) : Nat :=
  match cs with
  | [] => 0
  | c :: rs => weightAt d c.toPostings + totalScore rs d

/-- Tổng cận trên `∑ ub` của danh sách con trỏ `cs`. -/
def sumUb : List ActiveCursor → Nat
  | [] => 0
  | c :: rs => c.ub + sumUb rs

/-- Tổng số posting còn lại trên tất cả con trỏ (đại lượng giảm ngặt cho chứng minh dừng). -/
def totalPostings : List ActiveCursor → Nat
  | [] => 0
  | c :: rs => c.numPostings + totalPostings rs

theorem totalPostings_cons (c : ActiveCursor) (rs : List ActiveCursor) :
    totalPostings (c :: rs) = c.numPostings + totalPostings rs := rfl

theorem totalScore_append (xs ys : List ActiveCursor) (d : Nat) :
    totalScore (xs ++ ys) d = totalScore xs d + totalScore ys d := by
  induction xs with
  | nil => simp [totalScore]
  | cons c rs ih =>
    simp only [List.cons_append, totalScore, ih]
    omega

theorem sumUb_append (xs ys : List ActiveCursor) :
    sumUb (xs ++ ys) = sumUb xs + sumUb ys := by
  induction xs with
  | nil => simp [sumUb]
  | cons c rs ih =>
    simp only [List.cons_append, sumUb, ih]
    omega

theorem totalPostings_append (xs ys : List ActiveCursor) :
    totalPostings (xs ++ ys) = totalPostings xs + totalPostings ys := by
  induction xs with
  | nil => simp [totalPostings]
  | cons c rs ih =>
    simp only [List.cons_append, totalPostings, ih]
    omega

theorem totalScore_le_sumUb (cs : List ActiveCursor) (d : Nat) (hv : AllValid cs) :
    totalScore cs d ≤ sumUb cs := by
  induction cs with
  | nil => exact Nat.le_refl 0
  | cons c rs ih =>
    have hc : weightAt d c.toPostings ≤ c.ub := weightAt_le_ub d c.ub c.toPostings hv.1.2.2
    have hrs : totalScore rs d ≤ sumUb rs := ih hv.2
    unfold totalScore sumUb
    omega

theorem totalScore_eq_zero_of_all_gt (cs : List ActiveCursor) (d : Nat)
    (hv : AllValid cs) (hgt : ∀ c ∈ cs, d < c.curDoc) :
    totalScore cs d = 0 := by
  induction cs with
  | nil => rfl
  | cons c rs ih =>
    have hc0 : weightAt d c.toPostings = 0 :=
      weightAt_eq_zero_of_lt_head (hgt c (List.mem_cons.mpr (Or.inl rfl))) hv.1.1
    have hrs0 : totalScore rs d = 0 :=
      ih hv.2 (fun r hr => hgt r (List.mem_cons.mpr (Or.inr hr)))
    unfold totalScore
    omega

/-- Danh sách con trỏ được sắp xếp không giảm theo `curDoc`: `c₀.curDoc ≤ c₁.curDoc ≤ ...`. -/
def CursorsSorted : List ActiveCursor → Prop
  | [] => True
  | c :: rs => (∀ r ∈ rs, c.curDoc ≤ r.curDoc) ∧ CursorsSorted rs

theorem cursorsSorted_append_right {xs ys : List ActiveCursor}
    (hs : CursorsSorted (xs ++ ys)) : CursorsSorted ys := by
  induction xs with
  | nil => exact hs
  | cons _ rs ih => exact ih hs.2

/-- Chèn con trỏ vào danh sách đã sắp xếp theo `curDoc` tăng dần. -/
def insertCursor (c : ActiveCursor) : List ActiveCursor → List ActiveCursor
  | [] => [c]
  | h :: t => if c.curDoc ≤ h.curDoc then c :: h :: t else h :: insertCursor c t

/-- Sắp xếp danh sách con trỏ theo `curDoc` tăng dần. -/
def sortCursors : List ActiveCursor → List ActiveCursor
  | [] => []
  | c :: rs => insertCursor c (sortCursors rs)

theorem mem_insertCursor {x c : ActiveCursor} {cs : List ActiveCursor} :
    x ∈ insertCursor c cs ↔ x = c ∨ x ∈ cs := by
  induction cs with
  | nil =>
    simp [insertCursor]
  | cons h t ih =>
    unfold insertCursor
    split
    · simp only [List.mem_cons]
    · simp only [List.mem_cons, ih]
      constructor
      · intro hor
        cases hor with
        | inl heq => exact Or.inr (Or.inl heq)
        | inr hrest =>
          cases hrest with
          | inl hc => exact Or.inl hc
          | inr ht => exact Or.inr (Or.inr ht)
      · intro hor
        cases hor with
        | inl hc => exact Or.inr (Or.inl hc)
        | inr hrest =>
          cases hrest with
          | inl hh => exact Or.inl hh
          | inr ht => exact Or.inr (Or.inr ht)

theorem mem_sortCursors {x : ActiveCursor} {cs : List ActiveCursor} :
    x ∈ sortCursors cs ↔ x ∈ cs := by
  induction cs with
  | nil => simp [sortCursors]
  | cons c rs ih =>
    simp only [sortCursors, mem_insertCursor, List.mem_cons, ih]

theorem insertCursor_sorted (c : ActiveCursor) (cs : List ActiveCursor)
    (hs : CursorsSorted cs) : CursorsSorted (insertCursor c cs) := by
  induction cs with
  | nil =>
    exact ⟨(fun _ h => by cases h), trivial⟩
  | cons h t ih =>
    unfold insertCursor
    split
    · rename_i hle
      refine ⟨?_, hs⟩
      intro r hr
      cases List.mem_cons.mp hr with
      | inl heq => rw [heq]; exact hle
      | inr hmem =>
        have hht := hs.1 r hmem
        omega
    · rename_i hgt
      refine ⟨?_, ih hs.2⟩
      intro r hr
      cases mem_insertCursor.mp hr with
      | inl heq => rw [heq]; omega
      | inr hmem => exact hs.1 r hmem

theorem sortCursors_sorted (cs : List ActiveCursor) : CursorsSorted (sortCursors cs) := by
  induction cs with
  | nil => trivial
  | cons c rs ih => exact insertCursor_sorted c (sortCursors rs) ih

theorem sortCursors_allValid {cs : List ActiveCursor} (hv : AllValid cs) :
    AllValid (sortCursors cs) := by
  rw [allValid_iff] at hv ⊢
  intro c hc
  exact hv c (mem_sortCursors.mp hc)

theorem totalScore_insertCursor (c : ActiveCursor) (cs : List ActiveCursor) (d : Nat) :
    totalScore (insertCursor c cs) d = weightAt d c.toPostings + totalScore cs d := by
  induction cs with
  | nil => simp [insertCursor, totalScore]
  | cons h t ih =>
    unfold insertCursor
    split
    · rfl
    · simp only [totalScore, ih]
      omega

theorem totalScore_sortCursors (cs : List ActiveCursor) (d : Nat) :
    totalScore (sortCursors cs) d = totalScore cs d := by
  induction cs with
  | nil => rfl
  | cons c rs ih =>
    simp only [sortCursors, totalScore_insertCursor, totalScore, ih]

theorem totalPostings_insertCursor (c : ActiveCursor) (cs : List ActiveCursor) :
    totalPostings (insertCursor c cs) = c.numPostings + totalPostings cs := by
  induction cs with
  | nil => simp [insertCursor, totalPostings]
  | cons h t ih =>
    unfold insertCursor
    split
    · rfl
    · simp only [totalPostings, ih]
      omega

theorem totalPostings_sortCursors (cs : List ActiveCursor) :
    totalPostings (sortCursors cs) = totalPostings cs := by
  induction cs with
  | nil => rfl
  | cons c rs ih =>
    simp only [sortCursors, totalPostings_insertCursor, totalPostings, ih]

/--
Tìm con trỏ trụ (pivot) đầu tiên sao cho tổng cận trên tích lũy đạt `≥ threshold`.
Trả về `some (pref, piv, suff)` với `cs = pref ++ piv :: suff` và `sumUb pref < threshold`,
hoặc `none` nếu toàn bộ `sumUb cs < threshold` (khi `threshold > 0`).
-/
def findPivotAux (threshold acc : Nat) :
    List ActiveCursor → Option (List ActiveCursor × ActiveCursor × List ActiveCursor)
  | [] => none
  | c :: rs =>
    if acc + c.ub ≥ threshold then
      some ([], c, rs)
    else
      match findPivotAux threshold (acc + c.ub) rs with
      | none => none
      | some (pref, piv, suff) => some (c :: pref, piv, suff)

def findPivot (threshold : Nat) (cs : List ActiveCursor) :
    Option (List ActiveCursor × ActiveCursor × List ActiveCursor) :=
  findPivotAux threshold 0 cs

theorem findPivotAux_eq_append {threshold acc : Nat} {cs pref suff : List ActiveCursor}
    {piv : ActiveCursor}
    (h : findPivotAux threshold acc cs = some (pref, piv, suff)) :
    cs = pref ++ piv :: suff := by
  induction cs generalizing acc pref with
  | nil => cases h
  | cons c rs ih =>
    unfold findPivotAux at h
    split at h
    · cases h
      rfl
    · cases hrec : findPivotAux threshold (acc + c.ub) rs with
      | none => rw [hrec] at h; cases h
      | some res =>
        rcases res with ⟨p', piv', s'⟩
        rw [hrec] at h
        cases h
        have hsub := ih hrec
        rw [hsub]
        rfl

theorem findPivot_eq_append {threshold : Nat} {cs pref suff : List ActiveCursor}
    {piv : ActiveCursor}
    (h : findPivot threshold cs = some (pref, piv, suff)) :
    cs = pref ++ piv :: suff :=
  findPivotAux_eq_append h

theorem findPivotAux_prefix_lt {threshold acc : Nat} {cs pref suff : List ActiveCursor}
    {piv : ActiveCursor}
    (hacc : acc < threshold)
    (h : findPivotAux threshold acc cs = some (pref, piv, suff)) :
    acc + sumUb pref < threshold := by
  induction cs generalizing acc pref with
  | nil => cases h
  | cons c rs ih =>
    unfold findPivotAux at h
    split at h
    · cases h
      unfold sumUb
      omega
    · rename_i hlt
      cases hrec : findPivotAux threshold (acc + c.ub) rs with
      | none => rw [hrec] at h; cases h
      | some res =>
        rcases res with ⟨p', piv', s'⟩
        rw [hrec] at h
        cases h
        have hsub := ih (by omega) hrec
        unfold sumUb
        omega

theorem findPivot_prefix_lt {threshold : Nat} {cs pref suff : List ActiveCursor}
    {piv : ActiveCursor}
    (hth : 0 < threshold)
    (h : findPivot threshold cs = some (pref, piv, suff)) :
    sumUb pref < threshold := by
  have hlt := findPivotAux_prefix_lt hth h
  omega

theorem findPivotAux_ge {threshold acc : Nat} {cs pref suff : List ActiveCursor}
    {piv : ActiveCursor}
    (h : findPivotAux threshold acc cs = some (pref, piv, suff)) :
    threshold ≤ acc + sumUb pref + piv.ub := by
  induction cs generalizing acc pref with
  | nil => cases h
  | cons c rs ih =>
    unfold findPivotAux at h
    split at h
    · rename_i hge
      cases h
      unfold sumUb
      omega
    · cases hrec : findPivotAux threshold (acc + c.ub) rs with
      | none => rw [hrec] at h; cases h
      | some res =>
        rcases res with ⟨p', piv', s'⟩
        rw [hrec] at h
        cases h
        have hsub := ih hrec
        unfold sumUb
        omega

theorem findPivot_ge {threshold : Nat} {cs pref suff : List ActiveCursor}
    {piv : ActiveCursor}
    (h : findPivot threshold cs = some (pref, piv, suff)) :
    threshold ≤ sumUb pref + piv.ub := by
  have hge := findPivotAux_ge h
  omega

theorem findPivotAux_none_sumUb_lt {threshold acc : Nat} {cs : List ActiveCursor}
    (hacc : acc < threshold)
    (h : findPivotAux threshold acc cs = none) :
    acc + sumUb cs < threshold := by
  induction cs generalizing acc with
  | nil =>
    unfold sumUb
    omega
  | cons c rs ih =>
    unfold findPivotAux at h
    split at h
    · cases h
    · rename_i hlt
      cases hrec : findPivotAux threshold (acc + c.ub) rs with
      | none =>
        have hsub := ih (by omega) hrec
        unfold sumUb
        omega
      | some res =>
        rw [hrec] at h
        cases h

theorem findPivot_none_sumUb_lt {threshold : Nat} {cs : List ActiveCursor}
    (hth : 0 < threshold)
    (h : findPivot threshold cs = none) :
    sumUb cs < threshold := by
  have hlt := findPivotAux_none_sumUb_lt hth h
  omega

/-! ## Phần 4: Định lý T5.1 (An toàn cắt tỉa) & T5.2 (An toàn dừng sớm) -/

/--
**Định lý T5.1 (An toàn cắt tỉa trước pivot):**
Khi danh sách con trỏ đã sắp xếp theo `curDoc` và `findPivot θ cs = some (pref, piv, suff)` với `θ > 0`,
mọi tài liệu `d < piv.curDoc` đều có tổng điểm thực `totalScore cs d < θ` (nghiêm ngặt).
Do đó mọi tài liệu `h` trong top-k hiện tại (có `h.score ≥ θ`) đều xếp trên `d` theo quan hệ phá hòa `better`,
kể cả khi `d < h.docId`.
-/
theorem wand_pruning_safe {cs pref suff : List ActiveCursor} {piv : ActiveCursor}
    {θ d : Nat}
    (hv : AllValid cs) (hsorted : CursorsSorted cs)
    (hth : 0 < θ) (hpiv : findPivot θ cs = some (pref, piv, suff))
    (hd : d < piv.curDoc) :
    totalScore cs d < θ := by
  have hsplit : cs = pref ++ piv :: suff := findPivot_eq_append hpiv
  rw [hsplit] at hv hsorted ⊢
  have hvBoth := allValid_append.mp hv
  have hsRight : CursorsSorted (piv :: suff) := cursorsSorted_append_right hsorted
  have hzeroRight : totalScore (piv :: suff) d = 0 := by
    apply totalScore_eq_zero_of_all_gt _ _ hvBoth.2
    intro c hc
    cases List.mem_cons.mp hc with
    | inl heq => rw [heq]; exact hd
    | inr hmem =>
      have hle := hsRight.1 c hmem
      omega
  have hprefLe : totalScore pref d ≤ sumUb pref := totalScore_le_sumUb pref d hvBoth.1
  have hprefLt : sumUb pref < θ := findPivot_prefix_lt hth hpiv
  rw [totalScore_append, hzeroRight]
  omega

/-- Hệ quả T5.1b: Không một tài liệu nào trước pivot có thể đánh bại bất kỳ phần tử nào có điểm `≥ θ`. -/
theorem wand_pruning_cannot_beat {cs pref suff : List ActiveCursor} {piv : ActiveCursor}
    {θ d : Nat} {h : ScoredDoc}
    (hv : AllValid cs) (hsorted : CursorsSorted cs)
    (hth : 0 < θ) (hpiv : findPivot θ cs = some (pref, piv, suff))
    (hd : d < piv.curDoc) (hh : θ ≤ h.score) :
    better h ⟨d, totalScore cs d⟩ ∧ ¬ better ⟨d, totalScore cs d⟩ h := by
  have hlt : totalScore cs d < θ := wand_pruning_safe hv hsorted hth hpiv hd
  have hb : better h ⟨d, totalScore cs d⟩ := Or.inl (by dsimp only; omega)
  exact ⟨hb, better_asymm hb⟩

/--
**Định lý T5.2 (An toàn dừng sớm):**
Nếu `findPivot θ cs = none` với `θ > 0` thì mọi tài liệu `d` còn lại đều có `totalScore cs d < θ`,
không thể lọt vào top-k.
-/
theorem wand_early_stop_safe {cs : List ActiveCursor} {θ : Nat}
    (hv : AllValid cs) (hth : 0 < θ) (hnone : findPivot θ cs = none) :
    ∀ d : Nat, totalScore cs d < θ := by
  intro d
  have hle : totalScore cs d ≤ sumUb cs := totalScore_le_sumUb cs d hv
  have hlt : sumUb cs < θ := findPivot_none_sumUb_lt hth hnone
  omega

/-! ## Phần 5: Định lý T5.3 (Chấm điểm chính xác tại pivot) & T5.4 (Nhảy con trỏ an toàn) -/

/-- Ghép tùy chọn con trỏ vào đầu danh sách (loại bỏ khi `none`, tương ứng `NO_MORE_DOCS`). -/
def optionCons (oc : Option ActiveCursor) (rs : List ActiveCursor) : List ActiveCursor :=
  match oc with
  | none => rs
  | some c => c :: rs

/-- Tiến con trỏ thêm 1 bước (`next()`). -/
def nextCursor (c : ActiveCursor) : Option ActiveCursor :=
  match c.tail with
  | [] => none
  | (d, w) :: rest => some ⟨c.ub, d, w, rest⟩

/-- Nhảy con trỏ tới tài liệu nhỏ nhất `≥ target` (`skip_to(target)`). -/
def skipCursor (target : Nat) (c : ActiveCursor) : Option ActiveCursor :=
  match skipTo target c.toPostings with
  | [] => none
  | (d, w) :: rest => some ⟨c.ub, d, w, rest⟩

theorem totalPostings_optionCons_next (c : ActiveCursor) (rs : List ActiveCursor) :
    totalPostings (optionCons (nextCursor c) rs) = c.tail.length + totalPostings rs := by
  cases ht : c.tail with
  | nil =>
    simp [nextCursor, ht, optionCons]
  | cons p rest =>
    rcases p with ⟨d, w⟩
    simp [nextCursor, ht, optionCons, totalPostings, ActiveCursor.numPostings]
    omega

theorem nextCursor_valid {c c' : ActiveCursor}
    (hv : CursorValid c) (h : nextCursor c = some c') :
    CursorValid c' ∧ c.curDoc < c'.curDoc := by
  cases ht : c.tail with
  | nil => simp [nextCursor, ht] at h
  | cons p rest =>
    rcases p with ⟨d, w⟩
    simp only [nextCursor, ht] at h
    cases h
    have hss : StrictlySorted ((c.curDoc, c.curW) :: (d, w) :: rest) := by
      simpa [ActiveCursor.toPostings, ht] using hv.1
    have hpos : AllPositive ((c.curDoc, c.curW) :: (d, w) :: rest) := by
      simpa [ActiveCursor.toPostings, ht] using hv.2.1
    have hbnd : AllBounded c.ub ((c.curDoc, c.curW) :: (d, w) :: rest) := by
      simpa [ActiveCursor.toPostings, ht] using hv.2.2
    refine ⟨⟨hss.2, hpos.2, hbnd.2⟩, ?_⟩
    exact hss.1 (d, w) (List.mem_cons.mpr (Or.inl rfl))

theorem totalScore_optionCons_next_of_gt {c : ActiveCursor} {rs : List ActiveCursor} {d : Nat}
    (hgt : c.curDoc < d) :
    totalScore (optionCons (nextCursor c) rs) d =
      weightAt d c.toPostings + totalScore rs d := by
  have hne : ¬ (c.curDoc = d) := by omega
  cases ht : c.tail with
  | nil =>
    simp [nextCursor, ht, optionCons, ActiveCursor.toPostings, weightAt, hne]
  | cons p rest =>
    rcases p with ⟨nd, nw⟩
    simp [nextCursor, ht, optionCons, totalScore, ActiveCursor.toPostings, weightAt, hne]

theorem totalScore_optionCons_next_le {c : ActiveCursor} {rs : List ActiveCursor} {d : Nat}
    (hv : CursorValid c) :
    totalScore (optionCons (nextCursor c) rs) d ≤
      weightAt d c.toPostings + totalScore rs d := by
  cases ht : c.tail with
  | nil =>
    simp [nextCursor, ht, optionCons]
  | cons p rest =>
    rcases p with ⟨nd, nw⟩
    have hss : StrictlySorted ((c.curDoc, c.curW) :: (nd, nw) :: rest) := by
      simpa [ActiveCursor.toPostings, ht] using hv.1
    simp only [nextCursor, ht, optionCons, totalScore, ActiveCursor.toPostings]
    by_cases heq : c.curDoc = d
    · rw [weightAt_cons d c.curDoc c.curW ((nd, nw) :: rest)]
      split
      · have hzero : weightAt d ((nd, nw) :: rest) = 0 := by
          apply weightAt_eq_zero_of_all_gt
          intro q hq
          have hlt := hss.1 q hq
          omega
        omega
      · contradiction
    · rw [weightAt_cons d c.curDoc c.curW ((nd, nw) :: rest)]
      split
      · contradiction
      · exact Nat.le_refl _

/--
Chấm điểm chính xác tại `pivDoc` trên danh sách con trỏ đã sắp xếp:
cộng trọng số các con trỏ đứng tại đúng `pivDoc`, dừng sớm khi gặp con trỏ `> pivDoc`
và đẩy các con trỏ khớp bằng `nextCursor`.
-/
def evalAtPivot (pivDoc : Nat) : List ActiveCursor → Nat × List ActiveCursor
  | [] => (0, [])
  | c :: rs =>
    if c.curDoc = pivDoc then
      let res := evalAtPivot pivDoc rs
      (c.curW + res.1, optionCons (nextCursor c) res.2)
    else
      (0, c :: rs)

/-- Định lý T5.3a: Tổng điểm thu được từ `evalAtPivot` khớp tuyệt đối với `totalScore cs pivDoc`. -/
theorem evalAtPivot_score_eq {cs : List ActiveCursor} {pivDoc : Nat}
    (hv : AllValid cs) (hsorted : CursorsSorted cs)
    (hge : ∀ c ∈ cs, pivDoc ≤ c.curDoc) :
    (evalAtPivot pivDoc cs).1 = totalScore cs pivDoc := by
  induction cs with
  | nil => rfl
  | cons c rs ih =>
    unfold evalAtPivot
    split
    · rename_i heq
      have hih := ih hv.2 hsorted.2 (fun r hr => hge r (List.mem_cons.mpr (Or.inr hr)))
      simp only [totalScore, ActiveCursor.toPostings]
      rw [weightAt_cons]
      split
      · omega
      · contradiction
    · rename_i hne
      have hcge := hge c (List.mem_cons.mpr (Or.inl rfl))
      have hclt : pivDoc < c.curDoc := by omega
      have hzero : totalScore (c :: rs) pivDoc = 0 := by
        apply totalScore_eq_zero_of_all_gt _ _ hv
        intro r hr
        cases List.mem_cons.mp hr with
        | inl heq => rw [heq]; exact hclt
        | inr hmem =>
          have hle := hsorted.1 r hmem
          omega
      omega

/-- Định lý T5.3b: Sau `evalAtPivot pivDoc`, mọi con trỏ còn lại đều có `curDoc > pivDoc`. -/
theorem evalAtPivot_all_gt {cs : List ActiveCursor} {pivDoc : Nat}
    (hv : AllValid cs) (hsorted : CursorsSorted cs)
    (hge : ∀ c ∈ cs, pivDoc ≤ c.curDoc) :
    ∀ c' ∈ (evalAtPivot pivDoc cs).2, pivDoc < c'.curDoc := by
  induction cs with
  | nil =>
    intro _ h; cases h
  | cons c rs ih =>
    unfold evalAtPivot
    split
    · rename_i heq
      intro c' hc'
      have hrest := ih hv.2 hsorted.2 (fun r hr => hge r (List.mem_cons.mpr (Or.inr hr)))
      cases hnxt : nextCursor c with
      | none =>
        rw [hnxt] at hc'
        exact hrest c' hc'
      | some nc =>
        rw [hnxt] at hc'
        cases List.mem_cons.mp hc' with
        | inl hEq =>
          rw [hEq]
          have hlt := (nextCursor_valid hv.1 hnxt).2
          omega
        | inr hmem => exact hrest c' hmem
    · rename_i hne
      intro c' hc'
      have hcge := hge c (List.mem_cons.mpr (Or.inl rfl))
      cases List.mem_cons.mp hc' with
      | inl hEq => rw [hEq]; omega
      | inr hmem =>
        have hle := hsorted.1 c' hmem
        omega

/-- Định lý T5.3c: `evalAtPivot pivDoc` bảo toàn nguyên vẹn điểm của mọi tài liệu tương lai `d > pivDoc`. -/
theorem evalAtPivot_preserves_future {cs : List ActiveCursor} {pivDoc d : Nat}
    (hgt : pivDoc < d) :
    totalScore (evalAtPivot pivDoc cs).2 d = totalScore cs d := by
  induction cs with
  | nil => rfl
  | cons c rs ih =>
    unfold evalAtPivot
    split
    · rename_i heq
      have hcgt : c.curDoc < d := by omega
      rw [totalScore_optionCons_next_of_gt hcgt, ih]
      rfl
    · rfl

theorem evalAtPivot_totalScore_le {cs : List ActiveCursor} {pivDoc d : Nat}
    (hv : AllValid cs) :
    totalScore (evalAtPivot pivDoc cs).2 d ≤ totalScore cs d := by
  induction cs with
  | nil => exact Nat.le_refl 0
  | cons c rs ih =>
    unfold evalAtPivot
    split
    · dsimp only
      have h1 := totalScore_optionCons_next_le (rs := (evalAtPivot pivDoc rs).2) (d := d) hv.1
      have h2 := ih hv.2
      simp only [totalScore] at h1 ⊢
      omega
    · exact Nat.le_refl _

theorem evalAtPivot_allValid {cs : List ActiveCursor} {pivDoc : Nat}
    (hv : AllValid cs) : AllValid (evalAtPivot pivDoc cs).2 := by
  induction cs with
  | nil => trivial
  | cons c rs ih =>
    unfold evalAtPivot
    split
    · dsimp only
      have hrest := ih hv.2
      cases hnxt : nextCursor c with
      | none => exact hrest
      | some nc => exact ⟨(nextCursor_valid hv.1 hnxt).1, hrest⟩
    · exact hv

theorem evalAtPivot_postings_le (pivDoc : Nat) (cs : List ActiveCursor) :
    totalPostings (evalAtPivot pivDoc cs).2 ≤ totalPostings cs := by
  induction cs with
  | nil => exact Nat.le_refl 0
  | cons c rs ih =>
    unfold evalAtPivot
    split
    · dsimp only
      rw [totalPostings_optionCons_next, totalPostings_cons]
      unfold ActiveCursor.numPostings
      omega
    · exact Nat.le_refl _

theorem evalAtPivot_postings_lt {c0 : ActiveCursor} {rs : List ActiveCursor} {pivDoc : Nat}
    (heq : c0.curDoc = pivDoc) :
    totalPostings (evalAtPivot pivDoc (c0 :: rs)).2 < totalPostings (c0 :: rs) := by
  unfold evalAtPivot
  split
  · dsimp only
    have hle := evalAtPivot_postings_le pivDoc rs
    rw [totalPostings_optionCons_next, totalPostings_cons]
    unfold ActiveCursor.numPostings
    omega
  · contradiction

/-- Tính chất của `skipCursor`: bảo toàn hợp lệ, bảo toàn điểm `d ≥ target`, không làm tăng điểm, giảm ngặt `totalPostings`. -/
theorem skipCursor_valid {target : Nat} {c c' : ActiveCursor}
    (hv : CursorValid c) (h : skipCursor target c = some c') :
    CursorValid c' ∧ target ≤ c'.curDoc := by
  unfold skipCursor at h
  cases hsk : skipTo target c.toPostings with
  | nil => rw [hsk] at h; cases h
  | cons p rest =>
    rcases p with ⟨d', w'⟩
    rw [hsk] at h
    cases h
    have hss : StrictlySorted ((d', w') :: rest) := by
      rw [← hsk]; exact skipTo_preserves_sorted target c.toPostings hv.1
    have hpos : AllPositive ((d', w') :: rest) := by
      rw [← hsk]; exact skipTo_preserves_positive target c.toPostings hv.2.1
    have hbnd : AllBounded c.ub ((d', w') :: rest) := by
      rw [← hsk]; exact skipTo_preserves_bounded target c.ub c.toPostings hv.2.2
    have hge : target ≤ d' := skipTo_head_ge target d' w' rest c.toPostings hsk
    exact ⟨⟨hss, hpos, hbnd⟩, hge⟩

theorem totalScore_optionCons_skip_eq {target d : Nat} {c : ActiveCursor} {rs : List ActiveCursor}
    (hle : target ≤ d) :
    totalScore (optionCons (skipCursor target c) rs) d =
      weightAt d c.toPostings + totalScore rs d := by
  unfold skipCursor
  have hweq := weightAt_skipTo_eq target d hle c.toPostings
  cases hsk : skipTo target c.toPostings with
  | nil =>
    have hzero : weightAt d c.toPostings = 0 := by
      have h0 : weightAt d [] = weightAt d c.toPostings := by rw [← hsk]; exact hweq
      exact h0.symm
    simp only [optionCons, hzero]
    omega
  | cons p rest =>
    rcases p with ⟨d', w'⟩
    rw [hsk] at hweq
    simp only [optionCons, totalScore, ActiveCursor.toPostings]
    rw [hweq]
    rfl

theorem totalScore_optionCons_skip_le {target d : Nat} {c : ActiveCursor} {rs : List ActiveCursor}
    (hv : CursorValid c) :
    totalScore (optionCons (skipCursor target c) rs) d ≤
      weightAt d c.toPostings + totalScore rs d := by
  unfold skipCursor
  have hwle := weightAt_skipTo_le target d c.toPostings hv.1
  cases hsk : skipTo target c.toPostings with
  | nil =>
    simp [optionCons]
  | cons p rest =>
    rcases p with ⟨d', w'⟩
    rw [hsk] at hwle
    change weightAt d ((d', w') :: rest) + totalScore rs d ≤
      weightAt d c.toPostings + totalScore rs d
    omega

theorem totalPostings_optionCons_skip_lt {target : Nat} {c : ActiveCursor} {rs : List ActiveCursor}
    (hlt : c.curDoc < target) :
    totalPostings (optionCons (skipCursor target c) rs) <
      c.numPostings + totalPostings rs := by
  unfold skipCursor
  have hskEq : skipTo target c.toPostings = skipTo target c.tail := by
    rw [ActiveCursor.toPostings, skipTo_cons]
    split
    · rfl
    · omega
  have hlen : (skipTo target c.tail).length ≤ c.tail.length := skipTo_length_le target c.tail
  cases hsk : skipTo target c.toPostings with
  | nil =>
    simp only [optionCons, ActiveCursor.numPostings]
    omega
  | cons p rest =>
    rcases p with ⟨d', w'⟩
    rw [hsk] at hskEq
    have hlen' : ((d', w') :: rest).length ≤ c.tail.length := by
      rw [hskEq]; exact hlen
    simp only [optionCons, totalPostings, ActiveCursor.numPostings, List.length_cons] at hlen' ⊢
    omega

/--
**Định lý T5.4 (An toàn bỏ qua cho bất kỳ con trỏ nào trước pivot):**
Với mọi phân tách `pref = pL ++ c :: pR` mà `c.curDoc < piv.curDoc`
(bao gồm chiến lược chọn con trỏ có `df` lớn nhất trong `vn_ranker/wand.py`),
thay `c` bằng `skipCursor piv.curDoc c` sẽ:
- bảo toàn `AllValid`,
- giảm ngặt `totalPostings`,
- giữ nguyên điểm thực `totalScore` cho mọi `d ≥ piv.curDoc`,
- không làm tăng điểm cho bất kỳ `d` nào.
-/
theorem skip_any_prefix_cursor_safe {pL pR suff : List ActiveCursor} {c piv : ActiveCursor}
    (hv : AllValid (pL ++ (c :: (pR ++ piv :: suff))))
    (hlt : c.curDoc < piv.curDoc) :
    let cs' := pL ++ optionCons (skipCursor piv.curDoc c) (pR ++ piv :: suff)
    AllValid cs' ∧
    totalPostings cs' < totalPostings (pL ++ (c :: (pR ++ piv :: suff))) ∧
    (∀ d, piv.curDoc ≤ d → totalScore cs' d = totalScore (pL ++ (c :: (pR ++ piv :: suff))) d) ∧
    (∀ d, totalScore cs' d ≤ totalScore (pL ++ (c :: (pR ++ piv :: suff))) d) := by
  have hv1 := allValid_append.mp hv
  have hvc : CursorValid c := hv1.2.1
  have hvRest : AllValid (pR ++ piv :: suff) := hv1.2.2
  refine ⟨?_, ?_, ?_, ?_⟩
  · apply allValid_append.mpr
    refine ⟨hv1.1, ?_⟩
    cases hsk : skipCursor piv.curDoc c with
    | none => exact hvRest
    | some c' => exact ⟨(skipCursor_valid hvc hsk).1, hvRest⟩
  · have hlt' := totalPostings_optionCons_skip_lt (rs := pR ++ piv :: suff) hlt
    simp only [totalPostings_append, totalPostings] at hlt' ⊢
    omega
  · intro d hle
    have heq := totalScore_optionCons_skip_eq (rs := pR ++ piv :: suff) hle (c := c)
    simp only [totalScore_append, totalScore] at heq ⊢
    omega
  · intro d
    have hle := totalScore_optionCons_skip_le (target := piv.curDoc) (d := d)
      (rs := pR ++ piv :: suff) hvc
    simp only [totalScore_append, totalScore] at hle ⊢
    omega

/-! ## Phần 6: Tập Top-k sắp thứ tự và các bổ đề bảo toàn -/

/-- Danh sách Top-k sắp giảm ngặt theo quan hệ `better`. -/
def TopKSorted : List ScoredDoc → Prop
  | [] => True
  | h :: t => (∀ y ∈ t, better h y) ∧ TopKSorted t

def takeK {α : Type} : Nat → List α → List α
  | 0, _ => []
  | _ + 1, [] => []
  | n + 1, a :: t => a :: takeK n t

def dropK {α : Type} : Nat → List α → List α
  | 0, xs => xs
  | _ + 1, [] => []
  | n + 1, _ :: t => dropK n t

/-- Chèn `x` vào danh sách đã sắp giảm ngặt theo `better`. -/
def insertBetter (x : ScoredDoc) : List ScoredDoc → List ScoredDoc
  | [] => [x]
  | h :: t => if better x h then x :: h :: t else h :: insertBetter x t

/-- Cập nhật top-k: chèn `x` và giữ tối đa `k` phần tử tốt nhất. -/
def insertTopK (k : Nat) (x : ScoredDoc) (H : List ScoredDoc) : List ScoredDoc :=
  takeK k (insertBetter x H)

/-- Điểm ngưỡng `θ` của tập top-k (điểm của phần tử cuối cùng khi danh sách không rỗng). -/
def lastScore : List ScoredDoc → Nat
  | [] => 0
  | [h] => h.score
  | _ :: h2 :: t => lastScore (h2 :: t)

theorem takeK_append_dropK {α : Type} (k : Nat) (xs : List α) :
    takeK k xs ++ dropK k xs = xs := by
  induction k generalizing xs with
  | zero => rfl
  | succ n ih =>
    cases xs with
    | nil => rfl
    | cons a t => simp [takeK, dropK, ih]

theorem takeK_length_le {α : Type} (k : Nat) (xs : List α) :
    (takeK k xs).length ≤ k := by
  induction k generalizing xs with
  | zero => exact Nat.le_refl 0
  | succ n ih =>
    cases xs with
    | nil => exact Nat.zero_le _
    | cons _ t =>
      have h := ih t
      simp only [takeK, List.length_cons]
      omega

theorem takeK_length_eq {α : Type} (k : Nat) (xs : List α) (hle : k ≤ xs.length) :
    (takeK k xs).length = k := by
  induction k generalizing xs with
  | zero => rfl
  | succ n ih =>
    cases xs with
    | nil => simp at hle
    | cons _ t =>
      simp only [List.length_cons] at hle
      have h := ih t (by omega)
      simp only [takeK, List.length_cons, h]

theorem dropK_nonempty_imp_le {α : Type} {k : Nat} {xs : List α} {y : α}
    (hy : y ∈ dropK k xs) : k ≤ xs.length := by
  induction k generalizing xs with
  | zero => exact Nat.zero_le _
  | succ n ih =>
    cases xs with
    | nil => cases hy
    | cons _ t =>
      have h := ih hy
      simp only [List.length_cons]
      omega

theorem dropK_nonempty_of_lt {α : Type} {k : Nat} {xs : List α}
    (hlt : k < xs.length) : ∃ y, y ∈ dropK k xs := by
  induction k generalizing xs with
  | zero =>
    cases xs with
    | nil => simp at hlt
    | cons a _ => exact ⟨a, List.mem_cons.mpr (Or.inl rfl)⟩
  | succ n ih =>
    cases xs with
    | nil => simp at hlt
    | cons _ t =>
      simp only [List.length_cons] at hlt
      exact ih (by omega)

theorem takeK_append_self {α : Type} (xs ys : List α) :
    takeK xs.length (xs ++ ys) = xs := by
  induction xs with
  | nil => rfl
  | cons a t ih => simp [takeK, ih]

theorem topKSorted_append_left {xs ys : List ScoredDoc}
    (hs : TopKSorted (xs ++ ys)) : TopKSorted xs := by
  induction xs with
  | nil => trivial
  | cons a t ih =>
    refine ⟨?_, ih hs.2⟩
    intro y hy
    exact hs.1 y (List.mem_append.mpr (Or.inl hy))

theorem topKSorted_append_better {xs ys : List ScoredDoc}
    (hs : TopKSorted (xs ++ ys)) :
    ∀ a ∈ xs, ∀ b ∈ ys, better a b := by
  induction xs with
  | nil =>
    intro _ ha; cases ha
  | cons h t ih =>
    intro a ha b hb
    cases List.mem_cons.mp ha with
    | inl heq =>
      rw [heq]
      exact hs.1 b (List.mem_append.mpr (Or.inr hb))
    | inr hmem => exact ih hs.2 a hmem b hb

theorem mem_takeK_imp {α : Type} {k : Nat} {xs : List α} {x : α}
    (hx : x ∈ takeK k xs) : x ∈ xs := by
  rw [← takeK_append_dropK k xs]
  exact List.mem_append.mpr (Or.inl hx)

theorem mem_dropK_imp {α : Type} {k : Nat} {xs : List α} {x : α}
    (hx : x ∈ dropK k xs) : x ∈ xs := by
  rw [← takeK_append_dropK k xs]
  exact List.mem_append.mpr (Or.inr hx)

theorem takeK_sorted {k : Nat} {xs : List ScoredDoc} (hs : TopKSorted xs) :
    TopKSorted (takeK k xs) := by
  rw [← takeK_append_dropK k xs] at hs
  exact topKSorted_append_left hs

theorem takeK_mem_or_beaten {k : Nat} {xs : List ScoredDoc} {y : ScoredDoc}
    (hs : TopKSorted xs) (hy : y ∈ xs) :
    y ∈ takeK k xs ∨ ((takeK k xs).length = k ∧ ∀ h ∈ takeK k xs, better h y) := by
  have hsplit := takeK_append_dropK k xs
  rw [← hsplit] at hs hy
  cases List.mem_append.mp hy with
  | inl hIn => exact Or.inl hIn
  | inr hDrop =>
    refine Or.inr ⟨takeK_length_eq k xs (dropK_nonempty_imp_le hDrop), ?_⟩
    intro h hh
    exact topKSorted_append_better hs h hh y hDrop

theorem mem_insertBetter {y x : ScoredDoc} {H : List ScoredDoc} :
    y ∈ insertBetter x H ↔ y = x ∨ y ∈ H := by
  induction H with
  | nil => simp [insertBetter]
  | cons h t ih =>
    unfold insertBetter
    split
    · simp only [List.mem_cons]
    · simp only [List.mem_cons, ih]
      constructor
      · intro hor
        cases hor with
        | inl heq => exact Or.inr (Or.inl heq)
        | inr hrest =>
          cases hrest with
          | inl hx => exact Or.inl hx
          | inr ht => exact Or.inr (Or.inr ht)
      · intro hor
        cases hor with
        | inl hx => exact Or.inr (Or.inl hx)
        | inr hrest =>
          cases hrest with
          | inl hh => exact Or.inl hh
          | inr ht => exact Or.inr (Or.inr ht)

theorem length_insertBetter (x : ScoredDoc) (H : List ScoredDoc) :
    (insertBetter x H).length = H.length + 1 := by
  induction H with
  | nil => rfl
  | cons h t ih =>
    unfold insertBetter
    split
    · rfl
    · simp only [List.length_cons, ih]

theorem insertBetter_sorted {x : ScoredDoc} {H : List ScoredDoc}
    (hs : TopKSorted H) (hfresh : ∀ h ∈ H, h.docId ≠ x.docId) :
    TopKSorted (insertBetter x H) := by
  induction H with
  | nil =>
    exact ⟨(fun _ h => by cases h), trivial⟩
  | cons h t ih =>
    unfold insertBetter
    split
    · rename_i hbx
      refine ⟨?_, hs⟩
      intro y hy
      cases List.mem_cons.mp hy with
      | inl heq => rw [heq]; exact hbx
      | inr hmem => exact better_trans hbx (hs.1 y hmem)
    · rename_i hnbx
      have hne : h.docId ≠ x.docId := hfresh h (List.mem_cons.mpr (Or.inl rfl))
      have hbhx : better h x := better_of_not_better_ne hne hnbx
      refine ⟨?_, ih hs.2 (fun y hy => hfresh y (List.mem_cons.mpr (Or.inr hy)))⟩
      intro y hy
      cases mem_insertBetter.mp hy with
      | inl heq => rw [heq]; exact hbhx
      | inr hmem => exact hs.1 y hmem

theorem insertBetter_eq_append_of_all_better {x : ScoredDoc} {H : List ScoredDoc}
    (hall : ∀ h ∈ H, better h x) :
    insertBetter x H = H ++ [x] := by
  induction H with
  | nil => rfl
  | cons h t ih =>
    have hbhx : better h x := hall h (List.mem_cons.mpr (Or.inl rfl))
    have hnb : ¬ better x h := better_asymm hbhx
    unfold insertBetter
    split
    · contradiction
    · rw [ih (fun y hy => hall y (List.mem_cons.mpr (Or.inr hy)))]
      rfl

theorem insertTopK_noop_of_all_better {k : Nat} {x : ScoredDoc} {H : List ScoredDoc}
    (hlen : H.length = k) (hall : ∀ h ∈ H, better h x) :
    insertTopK k x H = H := by
  unfold insertTopK
  rw [insertBetter_eq_append_of_all_better hall, ← hlen, takeK_append_self]

theorem insertTopK_preserves_beaten {k : Nat} {x z : ScoredDoc} {H : List ScoredDoc}
    (hs : TopKSorted H) (hfresh : ∀ h ∈ H, h.docId ≠ x.docId)
    (hlen : H.length = k) (hbeat : ∀ h ∈ H, better h z) :
    (insertTopK k x H).length = k ∧ ∀ h' ∈ insertTopK k x H, better h' z := by
  have hsIns : TopKSorted (insertBetter x H) := insertBetter_sorted hs hfresh
  have hlenIns : (insertBetter x H).length = k + 1 := by
    rw [length_insertBetter, hlen]
  have hlenOut : (insertTopK k x H).length = k :=
    takeK_length_eq k (insertBetter x H) (by omega)
  refine ⟨hlenOut, ?_⟩
  intro h' hh'
  have hmem : h' ∈ insertBetter x H := mem_takeK_imp hh'
  cases mem_insertBetter.mp hmem with
  | inr hInH => exact hbeat h' hInH
  | inl heq =>
    subst heq
    obtain ⟨ev, hevDrop⟩ := dropK_nonempty_of_lt (k := k) (xs := insertBetter h' H) (by omega)
    have hsplit := takeK_append_dropK k (insertBetter h' H)
    rw [← hsplit] at hsIns
    have hbxEv : better h' ev := topKSorted_append_better hsIns h' hh' ev hevDrop
    have hevMem : ev ∈ insertBetter h' H := mem_dropK_imp hevDrop
    cases mem_insertBetter.mp hevMem with
    | inl hevX =>
      rw [hevX] at hbxEv
      exact False.elim (better_irrefl h' hbxEv)
    | inr hevH => exact better_trans hbxEv (hbeat ev hevH)

theorem lastScore_le_all {H : List ScoredDoc} (hs : TopKSorted H) :
    ∀ h ∈ H, lastScore H ≤ h.score := by
  induction H with
  | nil => intro _ hm; cases hm
  | cons a t ih =>
    cases t with
    | nil =>
      intro h hm
      cases List.mem_cons.mp hm with
      | inl heq => rw [heq]; exact Nat.le_refl _
      | inr hnil => cases hnil
    | cons b bs =>
      intro h hm
      have hih := ih hs.2
      simp only [lastScore]
      cases List.mem_cons.mp hm with
      | inl heq =>
        rw [heq]
        have h1 := hih b (List.mem_cons.mpr (Or.inl rfl))
        have h2 : b.score ≤ a.score := better_score_ge (hs.1 b (List.mem_cons.mpr (Or.inl rfl)))
        omega
      | inr hmem => exact hih h hmem

theorem lastScore_pos {H : List ScoredDoc} (hne : H ≠ [])
    (hpos : ∀ h ∈ H, 0 < h.score) : 0 < lastScore H := by
  induction H with
  | nil => exact False.elim (hne rfl)
  | cons a t ih =>
    cases t with
    | nil =>
      exact hpos a (List.mem_cons.mpr (Or.inl rfl))
    | cons b bs =>
      exact ih (by intro h; cases h) (fun y hy => hpos y (List.mem_cons.mpr (Or.inr hy)))

/-! ## Phần 7: Đặc tả Top-k chính xác, tính duy nhất và thuật toán WAND hoàn chỉnh -/

/-- Đặc tả toán học của tập top-k chính xác cho truy vấn `cs0` với kích thước tối đa `k`. -/
def IsExactTopK (cs0 : List ActiveCursor) (k : Nat) (H : List ScoredDoc) : Prop :=
  TopKSorted H ∧
  H.length ≤ k ∧
  (∀ x ∈ H, x.score = totalScore cs0 x.docId ∧ 0 < x.score) ∧
  (∀ d : Nat, 0 < totalScore cs0 d →
    ⟨d, totalScore cs0 d⟩ ∈ H ∨
    (H.length = k ∧ ∀ h ∈ H, better h ⟨d, totalScore cs0 d⟩))

theorem sorted_subset_length {H1 H2 : List ScoredDoc}
    (hs1 : TopKSorted H1) (hs2 : TopKSorted H2)
    (hsub : ∀ y ∈ H2, y ∈ H1) :
    H2.length ≤ H1.length ∧ (∀ x ∈ H1, x ∉ H2 → H2.length < H1.length) := by
  induction H1 generalizing H2 with
  | nil =>
    cases H2 with
    | nil =>
      exact ⟨Nat.le_refl 0, fun _ hx => by cases hx⟩
    | cons b _ =>
      exact False.elim (by cases hsub b (List.mem_cons.mpr (Or.inl rfl)))
  | cons a as ih =>
    cases H2 with
    | nil =>
      refine ⟨Nat.zero_le _, fun _ _ _ => ?_⟩
      simp only [List.length_cons, List.length_nil]
      omega
    | cons b bs =>
      have hbMem : b ∈ a :: as := hsub b (List.mem_cons.mpr (Or.inl rfl))
      cases List.mem_cons.mp hbMem with
      | inl hba =>
        subst hba
        have hsub' : ∀ y ∈ bs, y ∈ as := by
          intro y hy
          have hya : y ∈ b :: as := hsub y (List.mem_cons.mpr (Or.inr hy))
          cases List.mem_cons.mp hya with
          | inl heq =>
            rw [heq] at hy
            exact False.elim (better_irrefl b (hs2.1 b hy))
          | inr hmem => exact hmem
        have hrec := ih hs1.2 hs2.2 hsub'
        refine ⟨by simp only [List.length_cons]; omega, ?_⟩
        intro x hx hxnot
        cases List.mem_cons.mp hx with
        | inl hxb =>
          exact False.elim (hxnot (by rw [hxb]; exact List.mem_cons.mpr (Or.inl rfl)))
        | inr hxas =>
          have hxnotbs : x ∉ bs := fun hm => hxnot (List.mem_cons.mpr (Or.inr hm))
          have hlt := hrec.2 x hxas hxnotbs
          simp only [List.length_cons]
          omega
      | inr hbas =>
        have hab : better a b := hs1.1 b hbas
        have hsub' : ∀ y ∈ b :: bs, y ∈ as := by
          intro y hy
          have hya : y ∈ a :: as := hsub y hy
          cases List.mem_cons.mp hya with
          | inl heq =>
            rw [heq] at hy
            cases List.mem_cons.mp hy with
            | inl hba =>
              rw [hba] at hab
              exact False.elim (better_irrefl b hab)
            | inr habs =>
              exact False.elim (better_asymm hab (hs2.1 a habs))
          | inr hmem => exact hmem
        have hrec := ih hs1.2 hs2 hsub'
        have hle := hrec.1
        simp only [List.length_cons] at hle
        refine ⟨by simp only [List.length_cons]; omega, ?_⟩
        intro _ _ _
        simp only [List.length_cons]
        omega

theorem sorted_eq_of_mem_iff {H1 H2 : List ScoredDoc}
    (hs1 : TopKSorted H1) (hs2 : TopKSorted H2)
    (hiff : ∀ x, x ∈ H1 ↔ x ∈ H2) : H1 = H2 := by
  induction H1 generalizing H2 with
  | nil =>
    cases H2 with
    | nil => rfl
    | cons b _ =>
      have h := (hiff b).mpr (List.mem_cons.mpr (Or.inl rfl))
      cases h
  | cons a as ih =>
    cases H2 with
    | nil =>
      have h := (hiff a).mp (List.mem_cons.mpr (Or.inl rfl))
      cases h
    | cons b bs =>
      have haIn : a ∈ b :: bs := (hiff a).mp (List.mem_cons.mpr (Or.inl rfl))
      have hbIn : b ∈ a :: as := (hiff b).mpr (List.mem_cons.mpr (Or.inl rfl))
      have hab : a = b := by
        cases List.mem_cons.mp haIn with
        | inl heq => exact heq
        | inr hmem =>
          have hba : better b a := hs2.1 a hmem
          cases List.mem_cons.mp hbIn with
          | inl heq => exact heq.symm
          | inr hmem' =>
            exact False.elim (better_asymm hba (hs1.1 b hmem'))
      subst hab
      have hiffTail : ∀ x, x ∈ as ↔ x ∈ bs := by
        intro x
        constructor
        · intro hx
          have hIn := (hiff x).mp (List.mem_cons.mpr (Or.inr hx))
          cases List.mem_cons.mp hIn with
          | inl heq =>
            rw [heq] at hx
            exact False.elim (better_irrefl a (hs1.1 a hx))
          | inr hmem => exact hmem
        · intro hx
          have hIn := (hiff x).mpr (List.mem_cons.mpr (Or.inr hx))
          cases List.mem_cons.mp hIn with
          | inl heq =>
            rw [heq] at hx
            exact False.elim (better_irrefl a (hs2.1 a hx))
          | inr hmem => exact hmem
      rw [ih hs1.2 hs2.2 hiffTail]

/-- Tính duy nhất của tập top-k chính xác: mọi hai danh sách thỏa `IsExactTopK` đều trùng khít từng phần tử. -/
theorem isExactTopK_unique {cs0 : List ActiveCursor} {k : Nat} {H1 H2 : List ScoredDoc}
    (h1 : IsExactTopK cs0 k H1) (h2 : IsExactTopK cs0 k H2) : H1 = H2 := by
  have hsub : ∀ {A B : List ScoredDoc},
      IsExactTopK cs0 k A → IsExactTopK cs0 k B → ∀ x ∈ A, x ∈ B := by
    intro A B hA hB x hxA
    by_cases hxB : x ∈ B
    · exact hxB
    · have hxProp := hA.2.2.1 x hxA
      have hxEq : x = ⟨x.docId, totalScore cs0 x.docId⟩ := by
        cases x; simp only at hxProp ⊢; rw [hxProp.1]
      have hpos : 0 < totalScore cs0 x.docId := by omega
      have hOr := hB.2.2.2 x.docId hpos
      rw [← hxEq] at hOr
      cases hOr with
      | inl hIn => exact False.elim (hxB hIn)
      | inr hBeatB =>
        have hBsubA : ∀ y ∈ B, y ∈ A := by
          intro y hyB
          by_cases hyA : y ∈ A
          · exact hyA
          · have hyProp := hB.2.2.1 y hyB
            have hyEq : y = ⟨y.docId, totalScore cs0 y.docId⟩ := by
              cases y; simp only at hyProp ⊢; rw [hyProp.1]
            have hyPos : 0 < totalScore cs0 y.docId := by omega
            have hOrA := hA.2.2.2 y.docId hyPos
            rw [← hyEq] at hOrA
            cases hOrA with
            | inl hIn => exact False.elim (hyA hIn)
            | inr hBeatA =>
              exact False.elim (better_asymm (hBeatB.2 y hyB) (hBeatA.2 x hxA))
        have hlt := (sorted_subset_length hA.1 hB.1 hBsubA).2 x hxA hxB
        have hleA := hA.2.1
        have heqB := hBeatB.1
        omega
  exact sorted_eq_of_mem_iff h1.1 h2.1 (fun x => ⟨hsub h1 h2 x, hsub h2 h1 x⟩)

/--
Vòng lặp thuật toán WAND (`wandLoop`), mô phỏng trực tiếp vòng `while active` trong `vn_ranker/wand.py`.
Dừng ngặt theo tổng số posting còn lại `totalPostings cs`.
-/
def wandLoop (k : Nat) (cs : List ActiveCursor) (H : List ScoredDoc) : List ScoredDoc :=
  match _hcs' : sortCursors cs with
  | [] => H
  | c0 :: rs =>
    if H.length < k then
      let res := evalAtPivot c0.curDoc (c0 :: rs)
      wandLoop k res.2 (insertTopK k ⟨c0.curDoc, res.1⟩ H)
    else
      match _hpiv : findPivot (lastScore H) (c0 :: rs) with
      | none => H
      | some (pref, piv, suff) =>
        if _hlt : c0.curDoc < piv.curDoc then
          match pref with
          | [] => H
          | p0 :: prefRest =>
            let nextCs := optionCons (skipCursor piv.curDoc p0) (prefRest ++ piv :: suff)
            wandLoop k nextCs H
        else
          let res := evalAtPivot c0.curDoc (c0 :: rs)
          wandLoop k res.2 (insertTopK k ⟨c0.curDoc, res.1⟩ H)
termination_by totalPostings cs
decreasing_by
  · have h1 := evalAtPivot_postings_lt (c0 := c0) (rs := rs) (pivDoc := c0.curDoc) rfl
    have h2 : totalPostings (c0 :: rs) = totalPostings cs := by
      rw [← _hcs', totalPostings_sortCursors]
    omega
  · have hsplit := findPivot_eq_append _hpiv
    rw [List.cons_append] at hsplit
    cases hsplit
    have h1 := totalPostings_optionCons_skip_lt (target := piv.curDoc) (c := c0)
      (rs := prefRest ++ piv :: suff) _hlt
    have h2 : totalPostings (c0 :: (prefRest ++ piv :: suff)) = totalPostings cs := by
      rw [← _hcs', totalPostings_sortCursors]
    simp only [totalPostings] at h2
    omega
  · have h1 := evalAtPivot_postings_lt (c0 := c0) (rs := rs) (pivDoc := c0.curDoc) rfl
    have h2 : totalPostings (c0 :: rs) = totalPostings cs := by
      rw [← _hcs', totalPostings_sortCursors]
    omega

/-- Điểm vào thuật toán WAND top-k. -/
def wandSearch (k : Nat) (cs0 : List ActiveCursor) : List ScoredDoc :=
  wandLoop k cs0 []

/-- Bất biến vòng lặp toàn cục của WAND. -/
def WandInv (cs0 : List ActiveCursor) (k : Nat)
    (cs : List ActiveCursor) (H : List ScoredDoc) : Prop :=
  AllValid cs ∧
  TopKSorted H ∧
  H.length ≤ k ∧
  (∀ x ∈ H, x.score = totalScore cs0 x.docId ∧ 0 < x.score) ∧
  (∀ x ∈ H, ∀ c ∈ cs, x.docId < c.curDoc) ∧
  (∀ d : Nat, totalScore cs d ≤ totalScore cs0 d) ∧
  (∀ d : Nat, 0 < totalScore cs0 d →
    ⟨d, totalScore cs0 d⟩ ∈ H ∨
    (H.length = k ∧ ∀ h ∈ H, better h ⟨d, totalScore cs0 d⟩) ∨
    totalScore cs d = totalScore cs0 d)

theorem wandInv_sortCursors {cs0 cs : List ActiveCursor} {k : Nat} {H : List ScoredDoc}
    (hinv : WandInv cs0 k cs H) : WandInv cs0 k (sortCursors cs) H := by
  rcases hinv with ⟨hv, hts, hlen, hmem, hlt, hle, hcomp⟩
  refine ⟨sortCursors_allValid hv, hts, hlen, hmem, ?_, ?_, ?_⟩
  · intro x hx c hc
    exact hlt x hx c (mem_sortCursors.mp hc)
  · intro d
    rw [totalScore_sortCursors]
    exact hle d
  · intro d hpos
    rw [totalScore_sortCursors]
    exact hcomp d hpos

/-- Bước bảo toàn bất biến cho Trường hợp A (chấm điểm chính xác tại `c0.curDoc`). -/
theorem wandInv_evalStep {cs0 rs : List ActiveCursor} {c0 : ActiveCursor}
    {k : Nat} {H : List ScoredDoc}
    (hinv : WandInv cs0 k (c0 :: rs) H) (hsorted : CursorsSorted (c0 :: rs)) :
    let res := evalAtPivot c0.curDoc (c0 :: rs)
    WandInv cs0 k res.2 (insertTopK k ⟨c0.curDoc, res.1⟩ H) := by
  rcases hinv with ⟨hv, hts, hlen, hmem, hlt, hle, hcomp⟩
  have hgeAll : ∀ c ∈ c0 :: rs, c0.curDoc ≤ c.curDoc := by
    intro c hc
    cases List.mem_cons.mp hc with
    | inl heq => rw [heq]; exact Nat.le_refl _
    | inr hmem' => exact hsorted.1 c hmem'
  have hscoreEq : (evalAtPivot c0.curDoc (c0 :: rs)).1 = totalScore (c0 :: rs) c0.curDoc :=
    evalAtPivot_score_eq hv hsorted hgeAll
  have hscorePos : 0 < (evalAtPivot c0.curDoc (c0 :: rs)).1 := by
    rw [hscoreEq]
    have hwpos : 0 < c0.curW := hv.1.2.1.1
    simp only [totalScore, ActiveCursor.toPostings, weightAt, ↓reduceIte]
    omega
  have htruePos : 0 < totalScore cs0 c0.curDoc := by
    have h0 := hle c0.curDoc
    omega
  have hfresh : ∀ h ∈ H, h.docId ≠ c0.curDoc := by
    intro h hh heq
    have hlt' := hlt h hh c0 (List.mem_cons.mpr (Or.inl rfl))
    omega
  have hnextValid : AllValid (evalAtPivot c0.curDoc (c0 :: rs)).2 := evalAtPivot_allValid hv
  have hnextGt : ∀ c' ∈ (evalAtPivot c0.curDoc (c0 :: rs)).2, c0.curDoc < c'.curDoc :=
    evalAtPivot_all_gt hv hsorted hgeAll
  have hnextLe : ∀ d, totalScore (evalAtPivot c0.curDoc (c0 :: rs)).2 d ≤ totalScore cs0 d := by
    intro d
    exact Nat.le_trans (evalAtPivot_totalScore_le hv) (hle d)
  have hdNotInH : ⟨c0.curDoc, totalScore cs0 c0.curDoc⟩ ∉ H := by
    intro hin
    exact hfresh _ hin rfl
  cases hcomp c0.curDoc htruePos with
  | inl hin => exact False.elim (hdNotInH hin)
  | inr hrest =>
    cases hrest with
    | inl hBeatTrue =>
      -- Tài liệu `c0.curDoc` đã bị cắt tỉa một phần trước đó: điểm hiện tại `≤ S₀(d) < θ`,
      -- nên chắc chắn bị min-heap từ chối (`insertTopK` giữ nguyên `H`).
      have hleTrue : (evalAtPivot c0.curDoc (c0 :: rs)).1 ≤ totalScore cs0 c0.curDoc := by
        rw [hscoreEq]; exact hle c0.curDoc
      have hBeatCur : ∀ h ∈ H, better h ⟨c0.curDoc, (evalAtPivot c0.curDoc (c0 :: rs)).1⟩ := by
        intro h hh
        exact better_mono_right (hBeatTrue.2 h hh) hleTrue
      have hnoop : insertTopK k ⟨c0.curDoc, (evalAtPivot c0.curDoc (c0 :: rs)).1⟩ H = H :=
        insertTopK_noop_of_all_better hBeatTrue.1 hBeatCur
      dsimp only
      rw [hnoop]
      refine ⟨hnextValid, hts, hlen, hmem, ?_, hnextLe, ?_⟩
      · intro x hx c' hc'
        have hxlt := hlt x hx c0 (List.mem_cons.mpr (Or.inl rfl))
        have hclt := hnextGt c' hc'
        omega
      · intro d hpos
        by_cases hdeq : d = c0.curDoc
        · rw [hdeq]; exact Or.inr (Or.inl hBeatTrue)
        · cases hcomp d hpos with
          | inl h1 => exact Or.inl h1
          | inr h23 =>
            cases h23 with
            | inl h2 => exact Or.inr (Or.inl h2)
            | inr h3 =>
              have hdGt : c0.curDoc < d := by
                by_cases hlt' : d < c0.curDoc
                · have hz : totalScore (c0 :: rs) d = 0 :=
                    totalScore_eq_zero_of_all_gt (c0 :: rs) d hv
                      (fun c hc => by have := hgeAll c hc; omega)
                  omega
                · omega
              exact Or.inr (Or.inr (by rw [evalAtPivot_preserves_future hdGt, h3]))
    | inr hExactScore =>
      -- Trường hợp chính: chưa mất posting nào của `c0.curDoc`, điểm bằng đúng `totalScore cs0 c0.curDoc`.
      have hscoreTrue : (evalAtPivot c0.curDoc (c0 :: rs)).1 = totalScore cs0 c0.curDoc := by
        rw [hscoreEq, hExactScore]
      let x : ScoredDoc := ⟨c0.curDoc, (evalAtPivot c0.curDoc (c0 :: rs)).1⟩
      have hxEq : x = ⟨c0.curDoc, totalScore cs0 c0.curDoc⟩ := by
        dsimp [x]
        rw [hscoreTrue]
      have hsIns : TopKSorted (insertBetter x H) := insertBetter_sorted hts hfresh
      dsimp only
      refine ⟨hnextValid, takeK_sorted hsIns, takeK_length_le k _, ?_, ?_, hnextLe, ?_⟩
      · intro y hy
        have hym := mem_takeK_imp hy
        cases mem_insertBetter.mp hym with
        | inl heq =>
          rw [heq]
          exact ⟨hscoreTrue, hscorePos⟩
        | inr hInH => exact hmem y hInH
      · intro y hy c' hc'
        have hclt := hnextGt c' hc'
        have hym := mem_takeK_imp hy
        cases mem_insertBetter.mp hym with
        | inl heq => rw [heq]; exact hclt
        | inr hInH =>
          have hylt := hlt y hInH c0 (List.mem_cons.mpr (Or.inl rfl))
          omega
      · intro d hpos
        by_cases hdeq : d = c0.curDoc
        · rw [hdeq, ← hxEq]
          have hxMem : x ∈ insertBetter x H := mem_insertBetter.mpr (Or.inl rfl)
          cases takeK_mem_or_beaten (k := k) hsIns hxMem with
          | inl hIn => exact Or.inl hIn
          | inr hBeat => exact Or.inr (Or.inl hBeat)
        · cases hcomp d hpos with
          | inl hInH =>
            have hdMem : ⟨d, totalScore cs0 d⟩ ∈ insertBetter x H :=
              mem_insertBetter.mpr (Or.inr hInH)
            cases takeK_mem_or_beaten (k := k) hsIns hdMem with
            | inl hIn => exact Or.inl hIn
            | inr hBeat => exact Or.inr (Or.inl hBeat)
          | inr h23 =>
            cases h23 with
            | inl hBeat =>
              exact Or.inr (Or.inl (insertTopK_preserves_beaten hts hfresh hBeat.1 hBeat.2))
            | inr hEqS =>
              have hdGt : c0.curDoc < d := by
                by_cases hlt' : d < c0.curDoc
                · have hz : totalScore (c0 :: rs) d = 0 :=
                    totalScore_eq_zero_of_all_gt (c0 :: rs) d hv
                      (fun c hc => by have := hgeAll c hc; omega)
                  omega
                · omega
              exact Or.inr (Or.inr (by rw [evalAtPivot_preserves_future hdGt, hEqS]))

/-- Bước bảo toàn bất biến cho Trường hợp B (nhảy con trỏ đầu `p0` tới `piv.curDoc`). -/
theorem wandInv_skipStep {cs0 prefRest suff : List ActiveCursor} {p0 piv : ActiveCursor}
    {k : Nat} {H : List ScoredDoc}
    (hk : 0 < k) (hlenFull : H.length = k)
    (hinv : WandInv cs0 k (p0 :: (prefRest ++ piv :: suff)) H)
    (hsorted : CursorsSorted (p0 :: (prefRest ++ piv :: suff)))
    (hpiv : findPivot (lastScore H) (p0 :: (prefRest ++ piv :: suff)) =
            some (p0 :: prefRest, piv, suff))
    (hlt : p0.curDoc < piv.curDoc) :
    WandInv cs0 k (optionCons (skipCursor piv.curDoc p0) (prefRest ++ piv :: suff)) H := by
  rcases hinv with ⟨hv, hts, hlen, hmem, hltH, hle, hcomp⟩
  have hHne : H ≠ [] := by
    intro hnil
    rw [hnil] at hlenFull
    simp at hlenFull
    omega
  have hthPos : 0 < lastScore H := lastScore_pos hHne (fun h hh => (hmem h hh).2)
  have hSkip := skip_any_prefix_cursor_safe (pL := []) (pR := prefRest) (suff := suff)
    (c := p0) (piv := piv) hv hlt
  refine ⟨hSkip.1, hts, hlen, hmem, ?_, ?_, ?_⟩
  · intro x hx c' hc'
    cases hsk : skipCursor piv.curDoc p0 with
    | none =>
      rw [hsk] at hc'
      exact hltH x hx c' (List.mem_cons.mpr (Or.inr hc'))
    | some nc =>
      rw [hsk] at hc'
      cases List.mem_cons.mp hc' with
      | inl heq =>
        rw [heq]
        have hxlt := hltH x hx p0 (List.mem_cons.mpr (Or.inl rfl))
        have hncge := (skipCursor_valid hv.1 hsk).2
        omega
      | inr hmem' => exact hltH x hx c' (List.mem_cons.mpr (Or.inr hmem'))
  · intro d
    have h1 := hSkip.2.2.2 d
    have h2 := hle d
    simp only [List.nil_append] at h1
    omega
  · intro d hpos
    cases hcomp d hpos with
    | inl h1 => exact Or.inl h1
    | inr h23 =>
      cases h23 with
      | inl h2 => exact Or.inr (Or.inl h2)
      | inr h3 =>
        by_cases hge : piv.curDoc ≤ d
        · have heq := hSkip.2.2.1 d hge
          simp only [List.nil_append] at heq
          exact Or.inr (Or.inr (by rw [heq, h3]))
        · have hPrune : totalScore (p0 :: (prefRest ++ piv :: suff)) d < lastScore H :=
            wand_pruning_safe hv hsorted hthPos hpiv (by omega)
          refine Or.inr (Or.inl ⟨hlenFull, ?_⟩)
          intro h hh
          have hleH := lastScore_le_all hts h hh
          exact better_of_score_lt (by dsimp only; omega)

/-- Chứng minh quy nạp hoàn chỉnh: `wandLoop` luôn trả về tập top-k chính xác `IsExactTopK`. -/
theorem wandLoop_isExactTopK_aux (cs0 : List ActiveCursor) (k : Nat) (hk : 0 < k) :
    ∀ n : Nat, ∀ cs H, totalPostings cs ≤ n → WandInv cs0 k cs H →
      IsExactTopK cs0 k (wandLoop k cs H) := by
  intro n
  induction n with
  | zero =>
    intro cs H hbound hinv
    cases cs with
    | nil =>
      unfold wandLoop
      simp only [sortCursors]
      rcases hinv with ⟨_, hts, hlen, hmem, _, _, hcomp⟩
      refine ⟨hts, hlen, hmem, ?_⟩
      intro d hpos
      cases hcomp d hpos with
      | inl h1 => exact Or.inl h1
      | inr h23 =>
        cases h23 with
        | inl h2 => exact Or.inr h2
        | inr h3 =>
          have h0 : totalScore [] d = 0 := rfl
          rw [h0] at h3
          omega
    | cons c _ =>
      unfold totalPostings ActiveCursor.numPostings at hbound
      omega
  | succ m ih =>
    intro cs H hbound hinv
    have hinvS : WandInv cs0 k (sortCursors cs) H := wandInv_sortCursors hinv
    have hsortedS : CursorsSorted (sortCursors cs) := sortCursors_sorted cs
    have hpostS : totalPostings (sortCursors cs) = totalPostings cs := totalPostings_sortCursors cs
    unfold wandLoop
    split
    · rename_i hcsNil
      rw [hcsNil] at hinvS
      rcases hinvS with ⟨_, hts, hlen, hmem, _, _, hcomp⟩
      refine ⟨hts, hlen, hmem, ?_⟩
      intro d hpos
      cases hcomp d hpos with
      | inl h1 => exact Or.inl h1
      | inr h23 =>
        cases h23 with
        | inl h2 => exact Or.inr h2
        | inr h3 =>
          have h0 : totalScore [] d = 0 := rfl
          rw [h0] at h3
          omega
    · rename_i c0 rs hcsCons
      rw [hcsCons] at hinvS hsortedS hpostS
      split
      · -- Nhánh `H.length < k`: Trường hợp A
        have hltPost := evalAtPivot_postings_lt (c0 := c0) (rs := rs) (pivDoc := c0.curDoc) rfl
        exact ih _ _ (by omega) (wandInv_evalStep hinvS hsortedS)
      · rename_i hgeK
        have hlenFull : H.length = k := by
          have := hinvS.2.2.1
          omega
        split
        · -- Dừng sớm (`findPivot = none`)
          rename_i hnone
          rcases hinvS with ⟨hvS, hts, hlen, hmem, _, _, hcomp⟩
          have hHne : H ≠ [] := by
            intro hnil; rw [hnil] at hlenFull; simp at hlenFull; omega
          have hthPos : 0 < lastScore H := lastScore_pos hHne (fun h hh => (hmem h hh).2)
          refine ⟨hts, hlen, hmem, ?_⟩
          intro d hpos
          cases hcomp d hpos with
          | inl h1 => exact Or.inl h1
          | inr h23 =>
            cases h23 with
            | inl h2 => exact Or.inr h2
            | inr h3 =>
              have hltTh := wand_early_stop_safe hvS hthPos hnone d
              refine Or.inr ⟨hlenFull, ?_⟩
              intro h hh
              have hleH := lastScore_le_all hts h hh
              exact better_of_score_lt (by dsimp only; omega)
        · rename_i pref piv suff hpiv
          split
          · rename_i hltPiv
            split
            · -- `pref = []` mâu thuẫn với `c0.curDoc < piv.curDoc`
              have hsplit := findPivot_eq_append hpiv
              cases hsplit
              omega
            · -- Nhánh nhảy con trỏ (Trường hợp B)
              rename_i _ prefRest _
              have hsplit := findPivot_eq_append hpiv
              rw [List.cons_append] at hsplit
              cases hsplit
              have hltPost := totalPostings_optionCons_skip_lt (target := piv.curDoc)
                (c := c0) (rs := prefRest ++ piv :: suff) hltPiv
              simp only [totalPostings] at hpostS
              exact ih _ _ (by omega) (wandInv_skipStep hk hlenFull hinvS hsortedS hpiv hltPiv)
          · -- Nhánh `c0.curDoc = piv.curDoc`: Trường hợp A
            have hltPost := evalAtPivot_postings_lt (c0 := c0) (rs := rs) (pivDoc := c0.curDoc) rfl
            exact ih _ _ (by omega) (wandInv_evalStep hinvS hsortedS)

/-- Định lý T5.5a: `wandSearch k cs0` luôn thỏa mãn đặc tả `IsExactTopK cs0 k`. -/
theorem wandSearch_isExactTopK {k : Nat} {cs0 : List ActiveCursor}
    (hk : 0 < k) (hv : AllValid cs0) :
    IsExactTopK cs0 k (wandSearch k cs0) := by
  apply wandLoop_isExactTopK_aux cs0 k hk (totalPostings cs0) cs0 [] (Nat.le_refl _)
  refine ⟨hv, trivial, Nat.zero_le k, ?_, ?_, ?_, ?_⟩
  · intro _ hm; cases hm
  · intro _ hm; cases hm
  · intro _; exact Nat.le_refl _
  · intro _ _; exact Or.inr (Or.inr rfl)

/-! ## Phần 8: Tương đương tuyệt đối với tìm kiếm vét cạn (`exhaustiveSearch`) -/

def cursorDocIds (c : ActiveCursor) : List Nat :=
  c.toPostings.map Prod.fst

def allDocIds : List ActiveCursor → List Nat
  | [] => []
  | c :: rs => cursorDocIds c ++ allDocIds rs

def dedup : List Nat → List Nat
  | [] => []
  | d :: ds => if d ∈ ds then dedup ds else d :: dedup ds

def NoDup : List Nat → Prop
  | [] => True
  | d :: ds => d ∉ ds ∧ NoDup ds

def exhaustiveFold (cs0 : List ActiveCursor) (k : Nat) : List Nat → List ScoredDoc
  | [] => []
  | d :: ds => insertTopK k ⟨d, totalScore cs0 d⟩ (exhaustiveFold cs0 k ds)

/-- Tìm kiếm vét cạn chuẩn: chấm điểm mọi tài liệu xuất hiện trong chỉ mục và lấy top-k. -/
def exhaustiveSearch (k : Nat) (cs0 : List ActiveCursor) : List ScoredDoc :=
  exhaustiveFold cs0 k (dedup (allDocIds cs0))

theorem mem_dedup {x : Nat} {ds : List Nat} : x ∈ dedup ds ↔ x ∈ ds := by
  induction ds with
  | nil => simp [dedup]
  | cons d rest ih =>
    unfold dedup
    split
    · rename_i hIn
      rw [ih]
      constructor
      · intro hx; exact List.mem_cons.mpr (Or.inr hx)
      · intro hx
        cases List.mem_cons.mp hx with
        | inl heq => rw [heq]; exact hIn
        | inr hmem => exact hmem
    · simp only [List.mem_cons, ih]

theorem dedup_noDup (ds : List Nat) : NoDup (dedup ds) := by
  induction ds with
  | nil => trivial
  | cons d rest ih =>
    unfold dedup
    split
    · exact ih
    · rename_i hnot
      exact ⟨fun hm => hnot (mem_dedup.mp hm), ih⟩

theorem mem_map_fst_of_weightAt_pos {d : Nat} :
    ∀ ps : List Posting, 0 < weightAt d ps → d ∈ ps.map Prod.fst
  | [], h => by unfold weightAt at h; omega
  | (doc, w) :: rest, h => by
    unfold weightAt at h
    split at h
    · rename_i heq
      rw [← heq]
      exact List.mem_cons.mpr (Or.inl rfl)
    · exact List.mem_cons.mpr (Or.inr (mem_map_fst_of_weightAt_pos rest h))

theorem weightAt_pos_of_mem_map_fst {d : Nat} :
    ∀ ps : List Posting, AllPositive ps → d ∈ ps.map Prod.fst → 0 < weightAt d ps
  | [], _, h => by cases h
  | (doc, w) :: rest, hp, h => by
    unfold weightAt
    split
    · exact hp.1
    · rename_i hne
      cases List.mem_cons.mp h with
      | inl heq => exact False.elim (hne heq.symm)
      | inr hmem => exact weightAt_pos_of_mem_map_fst rest hp.2 hmem

theorem mem_allDocIds_of_totalScore_pos {cs : List ActiveCursor} {d : Nat}
    (hpos : 0 < totalScore cs d) : d ∈ allDocIds cs := by
  induction cs with
  | nil => unfold totalScore at hpos; omega
  | cons c rs ih =>
    unfold totalScore at hpos
    by_cases hw : 0 < weightAt d c.toPostings
    · exact List.mem_append.mpr (Or.inl (mem_map_fst_of_weightAt_pos c.toPostings hw))
    · exact List.mem_append.mpr (Or.inr (ih (by omega)))

theorem totalScore_pos_of_mem_allDocIds {cs : List ActiveCursor} {d : Nat}
    (hv : AllValid cs) (hmem : d ∈ allDocIds cs) : 0 < totalScore cs d := by
  induction cs with
  | nil => cases hmem
  | cons c rs ih =>
    unfold allDocIds at hmem
    unfold totalScore
    cases List.mem_append.mp hmem with
    | inl hc =>
      have hw := weightAt_pos_of_mem_map_fst c.toPostings hv.1.2.1 hc
      omega
    | inr hrs =>
      have hrest := ih hv.2 hrs
      omega

theorem exhaustiveFold_spec (cs0 : List ActiveCursor) (k : Nat) :
    ∀ ds : List Nat, NoDup ds → (∀ d ∈ ds, 0 < totalScore cs0 d) →
      let H := exhaustiveFold cs0 k ds
      TopKSorted H ∧
      H.length ≤ k ∧
      (∀ x ∈ H, x.docId ∈ ds ∧ x.score = totalScore cs0 x.docId ∧ 0 < x.score) ∧
      (∀ d ∈ ds, ⟨d, totalScore cs0 d⟩ ∈ H ∨
        (H.length = k ∧ ∀ h ∈ H, better h ⟨d, totalScore cs0 d⟩)) := by
  intro ds
  induction ds with
  | nil =>
    intro _ _
    exact ⟨trivial, Nat.zero_le k, (fun _ h => by cases h), (fun _ h => by cases h)⟩
  | cons d rest ih =>
    intro hnd hpos
    have hrec := ih hnd.2 (fun y hy => hpos y (List.mem_cons.mpr (Or.inr hy)))
    rcases hrec with ⟨hts, hlen, hmem, hcomp⟩
    let H := exhaustiveFold cs0 k rest
    let x : ScoredDoc := ⟨d, totalScore cs0 d⟩
    have hfresh : ∀ h ∈ H, h.docId ≠ x.docId := by
      intro h hh heq
      have hIn := (hmem h hh).1
      rw [heq] at hIn
      exact hnd.1 hIn
    have hsIns : TopKSorted (insertBetter x H) := insertBetter_sorted hts hfresh
    dsimp only [exhaustiveFold]
    refine ⟨takeK_sorted hsIns, takeK_length_le k _, ?_, ?_⟩
    · intro y hy
      have hym := mem_takeK_imp hy
      cases mem_insertBetter.mp hym with
      | inl heq =>
        rw [heq]
        exact ⟨List.mem_cons.mpr (Or.inl rfl), rfl, hpos d (List.mem_cons.mpr (Or.inl rfl))⟩
      | inr hInH =>
        have hp := hmem y hInH
        exact ⟨List.mem_cons.mpr (Or.inr hp.1), hp.2.1, hp.2.2⟩
    · intro q hq
      cases List.mem_cons.mp hq with
      | inl heq =>
        rw [heq]
        have hxMem : x ∈ insertBetter x H := mem_insertBetter.mpr (Or.inl rfl)
        exact takeK_mem_or_beaten (k := k) hsIns hxMem
      | inr hInRest =>
        cases hcomp q hInRest with
        | inl hInH =>
          have hqMem : ⟨q, totalScore cs0 q⟩ ∈ insertBetter x H :=
            mem_insertBetter.mpr (Or.inr hInH)
          exact takeK_mem_or_beaten (k := k) hsIns hqMem
        | inr hBeat =>
          exact Or.inr (insertTopK_preserves_beaten hts hfresh hBeat.1 hBeat.2)

theorem exhaustiveSearch_isExactTopK {k : Nat} {cs0 : List ActiveCursor}
    (hv : AllValid cs0) : IsExactTopK cs0 k (exhaustiveSearch k cs0) := by
  have hspec := exhaustiveFold_spec cs0 k (dedup (allDocIds cs0))
    (dedup_noDup _)
    (fun d hd => totalScore_pos_of_mem_allDocIds hv (mem_dedup.mp hd))
  rcases hspec with ⟨hts, hlen, hmem, hcomp⟩
  refine ⟨hts, hlen, fun x hx => (hmem x hx).2, ?_⟩
  intro d hpos
  exact hcomp d (mem_dedup.mpr (mem_allDocIds_of_totalScore_pos hpos))

/--
**Định lý T5.5 (Tính đúng đắn toàn cục của WAND — N2):**
Với mọi truy vấn hợp lệ `cs0` và mọi `k > 0`, thuật toán cắt tỉa động `wandSearch k cs0`
trả về kết quả trùng khớp tuyệt đối (cả tập tài liệu, điểm số và thứ tự phá hòa)
với tìm kiếm vét cạn `exhaustiveSearch k cs0`.
-/
theorem wandSearch_eq_exhaustive {k : Nat} {cs0 : List ActiveCursor}
    (hk : 0 < k) (hv : AllValid cs0) :
    wandSearch k cs0 = exhaustiveSearch k cs0 :=
  isExactTopK_unique (wandSearch_isExactTopK hk hv) (exhaustiveSearch_isExactTopK hv)

/-! ## Phần 9: Kiểm chứng tính toán trực tiếp trên các tình huống biên -/

/-- Ví dụ 1: Tìm pivot kích hoạt cắt tỉa (`sumUb pref = 3 < θ = 10 ≤ 3 + 8`). -/
private def exCursors : List ActiveCursor :=
  [ ⟨3, 1, 2, [(4, 3), (9, 1)]⟩
  , ⟨8, 4, 8, [(7, 5), (9, 7)]⟩
  , ⟨6, 5, 6, [(9, 6)]⟩
  ]

example :
    findPivot 10 exCursors =
      some ( [⟨3, 1, 2, [(4, 3), (9, 1)]⟩]
           , ⟨8, 4, 8, [(7, 5), (9, 7)]⟩
           , [⟨6, 5, 6, [(9, 6)]⟩] ) := by decide

/-- Ví dụ 2: Kết quả `wandSearch 2 exCursors` trùng khớp tuyệt đối với `exhaustiveSearch 2 exCursors`
    (top-2 là doc 9 điểm 14 và doc 4 điểm 11; doc 1 điểm 2 bị cắt tỉa an toàn). -/
example :
    wandSearch 2 exCursors = [⟨9, 14⟩, ⟨4, 11⟩] := by
  have hvalid : AllValid exCursors := by
    simp [exCursors, AllValid, CursorValid, ActiveCursor.toPostings,
      StrictlySorted, AllPositive, AllBounded]
  rw [wandSearch_eq_exhaustive (by omega) hvalid]
  decide

/-- Ví dụ 3 (Biên phá hòa): Hai tài liệu cùng điểm `= 10`, doc 2 có `docId` nhỏ hơn doc 5;
    điều kiện `≥ θ` đảm bảo không cắt tỉa nhầm tài liệu phá hòa. -/
private def exTieCursors : List ActiveCursor :=
  [ ⟨10, 2, 10, [(5, 10)]⟩
  , ⟨12, 1, 12, []⟩
  ]

example :
    wandSearch 2 exTieCursors = [⟨1, 12⟩, ⟨2, 10⟩] := by
  have hvalid : AllValid exTieCursors := by
    simp [exTieCursors, AllValid, CursorValid, ActiveCursor.toPostings,
      StrictlySorted, AllPositive, AllBounded]
  rw [wandSearch_eq_exhaustive (by omega) hvalid]
  decide

end ViSearch.T5
