/-!
# ViSearch — Kiểm chứng hình thức bằng Lean 4 (Yêu cầu M6)
Đề tài 04: ViSearch – Máy tìm kiếm văn bản tiếng Việt với chỉ mục ngược
Kiểm tra độc lập: `lean proofs/ViSearchProofs.lean`
-/

namespace ViSearch

/-! ## Phần 1: Posting list tăng ngặt -/

/-- Danh sách `xs` tăng ngặt (posting list không trùng lặp). -/
def Sorted : List Nat → Prop
  | []     => True
  | a :: t => (∀ y ∈ t, a < y) ∧ Sorted t

/-- Nếu `x < a` và `a :: t` tăng ngặt thì `x ∉ a :: t`. -/
theorem not_mem_of_lt_sorted {x a : Nat} {t : List Nat}
    (hxa : x < a) (hs : Sorted (a :: t)) : x ∉ a :: t := by
  intro hmem
  cases List.mem_cons.mp hmem with
  | inl heq => subst heq; omega
  | inr hxt =>
    have hax : a < x := hs.1 x hxt
    omega

/-! ## Phần 2: Yêu cầu T1 (Ứng viên M6) — Phép giao hai con trỏ & Bất biến vòng lặp -/

/--
Phép giao hai posting list tăng ngặt dạng vòng lặp hai con trỏ (đệ quy đuôi),
tương ứng vòng `while i < len(A) and j < len(B)` trong `core_index/set_ops.py`.
-/
def intersectLoop (acc xs ys : List Nat) : List Nat :=
  match xs, ys with
  | [], _ => acc.reverse
  | _, [] => acc.reverse
  | a :: as, b :: bs =>
    if a < b then
      intersectLoop acc as (b :: bs)
    else if b < a then
      intersectLoop acc (a :: as) bs
    else
      intersectLoop (a :: acc) as bs
termination_by xs.length + ys.length

/--
Định lý T1.1 (Bất biến vòng lặp):
Tại mọi bước với `Sorted xs` và `Sorted ys`, kết quả cuối luôn bằng `acc ∪ (xs ∩ ys)`.
-/
theorem intersectLoop_invariant (xs ys acc : List Nat) (x : Nat) :
    Sorted xs → Sorted ys →
    (x ∈ intersectLoop acc xs ys ↔ x ∈ acc ∨ (x ∈ xs ∧ x ∈ ys)) := by
  induction xs generalizing ys acc with
  | nil =>
    intro _ _
    unfold intersectLoop
    simp [List.mem_reverse]
  | cons a as iha =>
    induction ys generalizing acc with
    | nil =>
      intro _ _
      unfold intersectLoop
      simp [List.mem_reverse]
    | cons b bs ihb =>
      intro hxs hys
      unfold intersectLoop
      dsimp only
      split
      · rename_i hab
        rw [iha (b :: bs) acc hxs.2 hys]
        constructor
        · intro h
          cases h with
          | inl hacc  => exact Or.inl hacc
          | inr hpair => exact Or.inr ⟨List.mem_cons.mpr (Or.inr hpair.1), hpair.2⟩
        · intro h
          cases h with
          | inl hacc  => exact Or.inl hacc
          | inr hpair =>
            cases List.mem_cons.mp hpair.1 with
            | inl heq =>
              subst heq
              exact False.elim (not_mem_of_lt_sorted hab hys hpair.2)
            | inr hxt => exact Or.inr ⟨hxt, hpair.2⟩
      · rename_i hnab
        split
        · rename_i hba
          rw [ihb acc hxs hys.2]
          constructor
          · intro h
            cases h with
            | inl hacc  => exact Or.inl hacc
            | inr hpair => exact Or.inr ⟨hpair.1, List.mem_cons.mpr (Or.inr hpair.2)⟩
          · intro h
            cases h with
            | inl hacc  => exact Or.inl hacc
            | inr hpair =>
              cases List.mem_cons.mp hpair.2 with
              | inl heq =>
                subst heq
                exact False.elim (not_mem_of_lt_sorted hba hxs hpair.1)
              | inr hyt => exact Or.inr ⟨hpair.1, hyt⟩
        · rename_i hnba
          have hab : a = b := by omega
          subst b
          rw [iha bs (a :: acc) hxs.2 hys.2, List.mem_cons]
          constructor
          · intro h
            cases h with
            | inl hleft =>
              cases hleft with
              | inl heq =>
                subst heq
                exact Or.inr ⟨List.mem_cons.mpr (Or.inl rfl), List.mem_cons.mpr (Or.inl rfl)⟩
              | inr hacc => exact Or.inl hacc
            | inr hpair =>
              exact Or.inr ⟨List.mem_cons.mpr (Or.inr hpair.1), List.mem_cons.mpr (Or.inr hpair.2)⟩
          · intro h
            cases h with
            | inl hacc  => exact Or.inl (Or.inr hacc)
            | inr hpair =>
              cases List.mem_cons.mp hpair.1 with
              | inl heq => exact Or.inl (Or.inl heq)
              | inr hxt =>
                cases List.mem_cons.mp hpair.2 with
                | inl heq => exact Or.inl (Or.inl heq)
                | inr hyt => exact Or.inr ⟨hxt, hyt⟩

/-- Hệ quả T1.2 (Tính đúng đắn khi khởi tạo `acc = []`). -/
theorem intersectLoop_correct (xs ys : List Nat) (x : Nat)
    (hxs : Sorted xs) (hys : Sorted ys) :
    x ∈ intersectLoop [] xs ys ↔ x ∈ xs ∧ x ∈ ys := by
  rw [intersectLoop_invariant xs ys [] x hxs hys]
  simp

/-- Hàm đếm số bước lặp của phép giao hai con trỏ. -/
def intersectSteps (xs ys : List Nat) : Nat :=
  match xs, ys with
  | [], _ => 0
  | _, [] => 0
  | a :: as, b :: bs =>
    if a < b then 1 + intersectSteps as (b :: bs)
    else if b < a then 1 + intersectSteps (a :: as) bs
    else 1 + intersectSteps as bs
termination_by xs.length + ys.length

/-- Định lý T1.3 (Độ phức tạp tuyến tính `O(|A| + |B|)`). -/
theorem intersectSteps_le (xs ys : List Nat) :
    intersectSteps xs ys ≤ xs.length + ys.length := by
  induction xs generalizing ys with
  | nil =>
    unfold intersectSteps; dsimp only; omega
  | cons a as iha =>
    induction ys with
    | nil =>
      unfold intersectSteps; dsimp only; omega
    | cons b bs ihb =>
      unfold intersectSteps; dsimp only
      split
      · have h := iha (b :: bs)
        simp only [List.length_cons] at h ⊢
        omega
      · split
        · have h := ihb
          simp only [List.length_cons] at h ⊢
          omega
        · have h := iha bs
          simp only [List.length_cons]
          omega

/-! ## Phần 3: Yêu cầu T3 — Luật De Morgan & Sắp xếp thứ tự giao theo `df` -/

/-- Cây AST truy vấn Boole (tương ứng `query_engine/parser.py`). -/
inductive BoolQuery where
  | term (t : String)
  | and  (q1 q2 : BoolQuery)
  | or   (q1 q2 : BoolQuery)
  | not  (q : BoolQuery)
  deriving Repr, DecidableEq

/-- Ngữ nghĩa tập hợp `[[q]]` trên vũ trụ tài liệu `D`. -/
def evalBool (I : String → Nat → Bool) (D : Nat → Bool) : BoolQuery → Nat → Bool
  | .term t,    d => D d && I t d
  | .and q1 q2, d => evalBool I D q1 d && evalBool I D q2 d
  | .or  q1 q2, d => evalBool I D q1 d || evalBool I D q2 d
  | .not q,     d => D d && !(evalBool I D q d)

theorem evalBool_false_of_D_false (I : String → Nat → Bool) (D : Nat → Bool)
    (q : BoolQuery) (d : Nat) (hD : D d = false) :
    evalBool I D q d = false := by
  induction q with
  | term t            => simp [evalBool, hD]
  | and q1 q2 ih1 _   => simp [evalBool, ih1]
  | or  q1 q2 ih1 ih2 => simp [evalBool, ih1, ih2]
  | not q _           => simp [evalBool, hD]

/-- Pha 1 của `optimizer.py`: Đẩy `NOT` xuống lá bằng De Morgan & phủ định kép. -/
def toNNF (neg : Bool) : BoolQuery → BoolQuery
  | .term t    => if neg then .not (.term t) else .term t
  | .not q     => toNNF (!neg) q
  | .and q1 q2 => if neg then .or  (toNNF true q1) (toNNF true q2)
                         else .and (toNNF false q1) (toNNF false q2)
  | .or  q1 q2 => if neg then .and (toNNF true q1) (toNNF true q2)
                         else .or  (toNNF false q1) (toNNF false q2)

/-- Định lý T3.1: Biến đổi De Morgan & phủ định kép bảo toàn ngữ nghĩa. -/
theorem evalBool_toNNF (I : String → Nat → Bool) (D : Nat → Bool)
    (q : BoolQuery) (neg : Bool) (d : Nat) :
    evalBool I D (toNNF neg q) d =
      if neg then (D d && !(evalBool I D q d)) else evalBool I D q d := by
  cases hD : D d with
  | false =>
    rw [evalBool_false_of_D_false I D (toNNF neg q) d hD]
    rw [evalBool_false_of_D_false I D q d hD]
    cases neg <;> rfl
  | true =>
    induction q generalizing neg with
    | term t   => cases neg <;> simp [toNNF, evalBool, hD]
    | not q ih => cases neg <;> simp [toNNF, evalBool, ih, hD]
    | and q1 q2 ih1 ih2 =>
      cases neg with
      | false => simp [toNNF, evalBool, ih1, ih2]
      | true  =>
        simp [toNNF, evalBool, ih1, ih2, hD] <;>
          (cases evalBool I D q1 d <;> cases evalBool I D q2 d <;> rfl)
    | or q1 q2 ih1 ih2 =>
      cases neg with
      | false => simp [toNNF, evalBool, ih1, ih2]
      | true  =>
        simp [toNNF, evalBool, ih1, ih2, hD] <;>
          (cases evalBool I D q1 d <;> cases evalBool I D q2 d <;> rfl)

theorem toNNF_preserves_semantics (I : String → Nat → Bool) (D : Nat → Bool)
    (q : BoolQuery) (d : Nat) :
    evalBool I D (toNNF false q) d = evalBool I D q d := by
  rw [evalBool_toNNF]
  rfl

/-- Pha 2 của `optimizer.py`: Sắp xếp toán hạng `AND` theo `df` (`cost`) tăng dần. -/
def insertBy (cost : BoolQuery → Nat) (q : BoolQuery) : List BoolQuery → List BoolQuery
  | []     => [q]
  | h :: t => if cost q ≤ cost h then q :: h :: t else h :: insertBy cost q t

def sortByCost (cost : BoolQuery → Nat) : List BoolQuery → List BoolQuery
  | []      => []
  | q :: qs => insertBy cost q (sortByCost cost qs)

def evalAndList (I : String → Nat → Bool) (D : Nat → Bool) : List BoolQuery → Nat → Bool
  | [],      d => D d
  | q :: qs, d => evalBool I D q d && evalAndList I D qs d

theorem evalAndList_insertBy (I : String → Nat → Bool) (D : Nat → Bool)
    (cost : BoolQuery → Nat) (q : BoolQuery) (qs : List BoolQuery) (d : Nat) :
    evalAndList I D (insertBy cost q qs) d =
      (evalBool I D q d && evalAndList I D qs d) := by
  induction qs with
  | nil => simp [insertBy, evalAndList]
  | cons h t ih =>
    simp only [insertBy]
    split
    · rfl
    · simp only [evalAndList, ih]
      cases evalBool I D q d <;> cases evalBool I D h d <;> rfl

/-- Định lý T3.2: Sắp xếp thứ tự giao theo `df` tăng dần không đổi kết quả. -/
theorem evalAndList_sortByCost (I : String → Nat → Bool) (D : Nat → Bool)
    (cost : BoolQuery → Nat) (qs : List BoolQuery) (d : Nat) :
    evalAndList I D (sortByCost cost qs) d = evalAndList I D qs d := by
  induction qs with
  | nil          => rfl
  | cons q qs ih => simp only [sortByCost, evalAndList_insertBy, ih, evalAndList]

/-! ## Phần 4: Kiểm chứng tính toán trực tiếp trên ví dụ mẫu -/

example : intersectLoop [] [1, 3, 5, 7, 10] [2, 3, 5, 8, 10] = [3, 5, 10] := by
  simp [intersectLoop] <;> decide

example : intersectSteps [1, 3, 5, 7, 10] [2, 3, 5, 8, 10] = 7 := by
  simp [intersectSteps] <;> decide

example :
    toNNF false (.not (.or (.term "thue") (.term "phi"))) =
      .and (.not (.term "thue")) (.not (.term "phi")) := by decide
example :
    toNNF false (.not (.or (.term "thue") (.term "phi"))) =
      .and (.not (.term "thue")) (.not (.term "phi")) := by decide

end ViSearch