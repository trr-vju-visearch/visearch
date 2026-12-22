# Chứng minh T3 & BK-Tree: Tối ưu hóa truy vấn Boole và Cắt tỉa Tìm kiếm Gần đúng

Tài liệu trình bày chứng minh toán học chặt chẽ (kèm mã LaTeX sẵn dùng cho báo cáo khoa học nhóm ViSearch) cho các thuật toán trong `query_engine/optimizer.py`, `query_engine/evaluator.py` và `query_engine/bk_tree.py`.

---

## 1. Mô hình toán học của tập tài liệu và cây biểu thức truy vấn (AST)

Gọi $U$ là tập hữu hạn các mã tài liệu (`doc_id`) còn hiệu lực trong chỉ mục (đã loại bỏ các tài liệu bị đánh dấu xóa *tombstone*). Với mỗi từ khóa $t \in \Sigma^*$, ký hiệu $P(t) \subseteq U$ là danh sách đăng (*posting list*) chứa các `doc_id` được sắp xếp **tăng dần chặt**, với tần suất tài liệu $df(t) = |P(t)|$.

Hàm ngữ nghĩa $\llbracket E \rrbracket \subseteq U$ của một cây biểu thức truy vấn Boole $E$ được định nghĩa quy nạp như sau:
- $\llbracket t \rrbracket = P(t)$ (từ đơn `TermNode`).
- $\llbracket \text{"}t_1 \dots t_m\text{"} \rrbracket = \{ d \in \bigcap_{i=1}^m P(t_i) \mid \exists p \in \operatorname{pos}(t_1, d),\; \forall j \in \{1,\dots,m-1\},\; p + j \in \operatorname{pos}(t_{j+1}, d) \}$ (`PhraseNode`).
- $\llbracket \neg E \rrbracket = U \setminus \llbracket E \rrbracket$ (`NotNode`).
- $\llbracket E_1 \land \dots \land E_k \rrbracket = \bigcap_{i=1}^k \llbracket E_i \rrbracket$ (`AndNode`).
- $\llbracket E_1 \lor \dots \lor E_k \rrbracket = \bigcup_{i=1}^k \llbracket E_i \rrbracket$ (`OrNode`).

---

## 2. Định lý T3.1: Tính tương đương của dạng chuẩn phủ định (NNF) và phép hiệu

**Phát biểu:** Phép biến đổi đẩy phủ định xuống lá bằng luật De Morgan và khử phủ định kép ($\mathcal{N}(E)$ trong `_push_not_down`), kết hợp làm phẳng các nút `AND`/`OR` lồng nhau và chuyển tích khẳng định–phủ định sang phép hiệu tập hợp, bảo toàn tuyệt đối tập kết quả:
$$\llbracket \mathcal{O}(E) \rrbracket = \llbracket E \rrbracket$$
đồng thời với mọi biểu thức dạng $A \land \neg B_1 \land \dots \land \neg B_r$ (trong đó $A$ là giao các nhánh khẳng định), việc tính theo công thức hiệu tránh hoàn toàn thao tác tạo tập bù $U \setminus \llbracket B_i \rrbracket$ tốn chi phí $\Theta(|U|)$.

### Chứng minh

**Phần 1 — Tính đúng đắn theo đại số Boole:**
Quy nạp theo cấu trúc cây $E$:
- Với lá (`TermNode`, `PhraseNode`): $\mathcal{N}(E) = E$ nên hiển nhiên đúng.
- Phủ định kép: $\llbracket \neg(\neg A) \rrbracket = U \setminus (U \setminus \llbracket A \rrbracket) = \llbracket A \rrbracket$.
- Luật De Morgan cho phép giao:
  $$\llbracket \neg(A_1 \land \dots \land A_k) \rrbracket = U \setminus \bigcap_{i=1}^k \llbracket A_i \rrbracket = \bigcup_{i=1}^k (U \setminus \llbracket A_i \rrbracket) = \llbracket \neg A_1 \lor \dots \lor \neg A_k \rrbracket$$
- Luật De Morgan cho phép hợp:
  $$\llbracket \neg(A_1 \lor \dots \lor A_k) \rrbracket = U \setminus \bigcup_{i=1}^k \llbracket A_i \rrbracket = \bigcap_{i=1}^k (U \setminus \llbracket A_i \rrbracket) = \llbracket \neg A_1 \land \dots \land \neg A_k \rrbracket$$
- Tính kết hợp và giao hoán của $\cap$ và $\cup$ đảm bảo bước làm phẳng các nút `AND`/`OR` lồng nhau và hoán vị thứ tự các nhánh con không làm thay đổi tập kết quả.

**Phần 2 — Khử tập bù toàn cục bằng phép hiệu:**
Xét nút `AND` sau làm phẳng gồm các nhánh khẳng định $A_1, \dots, A_p$ ($p \ge 1$) và các nhánh phủ định $\neg B_1, \dots, \neg B_r$. Đặt $X = \bigcap_{i=1}^p \llbracket A_i \rrbracket \subseteq U$. Ta có:
$$X \cap \bigcap_{j=1}^r (U \setminus \llbracket B_j \rrbracket) = \big(\dots((X \setminus \llbracket B_1 \rrbracket) \setminus \llbracket B_2 \rrbracket) \dots \big) \setminus \llbracket B_r \rrbracket$$
Phép hiệu hai con trỏ `diff_sorted(X, B_j)` có độ phức tạp $O(|X| + |B_j|)$. Thay vì phải cấp phát và duyệt qua toàn bộ $|U|$ phần tử cho mỗi phép `NOT` ($O(r \cdot |U|)$), thuật toán chỉ duyệt tối đa $O(|X| + \sum_{j=1}^r |B_j|)$ và kết thúc sớm ngay khi tập trung gian rỗng. $\blacksquare$

---

## 3. Định lý T3.2: Tối ưu thứ tự thực hiện phép giao theo tần suất $df$ tăng dần

**Phát biểu:** Xét phép giao $k$ danh sách đăng đã sắp xếp $P_1, P_2, \dots, P_k$ bằng thuật toán hai con trỏ có chi phí $c(A, B) = |A| + |B|$. Sắp xếp các danh sách theo thứ tự độ dài tăng dần $|P_{\pi(1)}| \le |P_{\pi(2)}| \le \dots \le |P_{\pi(k)}|$ tối thiểu hóa cận trên xấu nhất của tổng số phép so sánh và kích thước tập trung gian tại mọi bước.

### Chứng minh

Với một hoán vị $\pi$ bất kỳ, đặt tập trung gian $R_1 = P_{\pi(1)}$ và $R_i = R_{i-1} \cap P_{\pi(i)}$ ($i = 2, \dots, k$). Do $R_i \subseteq R_{i-1}$ và $R_i \subseteq P_{\pi(i)}$, ta có chặn trên chặt tại mỗi bước:
$$|R_i| \le \min_{1 \le j \le i} |P_{\pi(j)}|$$
Tổng chi phí xấu nhất của toàn bộ chuỗi $k - 1$ phép giao là:
$$C(\pi) = \sum_{i=2}^{k} \big(|R_{i-1}| + |P_{\pi(i)}|\big) \le \sum_{i=2}^{k} \min_{1 \le j \le i-1} |P_{\pi(j)}| + \sum_{i=2}^{k} |P_{\pi(i)}|$$
Đặt $L_{\min} = \min_{1 \le j \le k} |P_j|$. Với hoán vị tăng dần $\pi^*$ sao cho $|P_{\pi^*(1)}| = L_{\min}$:
- Mọi tập trung gian đều thỏa mãn $|R_i| \le L_{\min}$ ngay từ bước đầu tiên.
- Tổng chi phí bị chặn trên bởi:
  $$C(\pi^*) \le (k - 1) L_{\min} + \sum_{i=2}^{k} |P_{\pi^*(i)}| = (k - 2) L_{\min} + \sum_{j=1}^{k} |P_j|$$
Ngược lại, nếu chọn phần tử đầu không phải nhỏ nhất ($|P_{\pi(1)}| > L_{\min}$), số hạng đầu tiên $|R_1| = |P_{\pi(1)}|$ và số hạng cộng dồn $\sum_{i=2}^k |P_{\pi(i)}|$ có thể khiến chi phí thực tế lớn hơn nhiều lần (đặc biệt trên văn bản tự nhiên tuân theo định luật Zipf, nơi $|P_{\max}| \gg |P_{\min}|$). Do đó, sắp xếp tăng dần theo $\widehat{df}$ (lấy trong $O(1)$ từ từ điển) luôn cho cận trên tốt nhất. $\blacksquare$

---

## 4. Định lý BK-Tree: Tính không bỏ sót (100% Recall) khi cắt tỉa theo bất đẳng thức tam giác

**Phát biểu:** Khoảng cách chỉnh sửa Levenshtein $d: \Sigma^* \times \Sigma^* \to \mathbb{N}$ là một **metric** trên không gian chuỗi. Trong cây BK (mọi con $v$ nối từ nút $u$ qua cạnh nhãn $e = d(u, v)$ đều thỏa $d(u, w) = e$ với mọi nút $w$ trong cây con gốc $v$), khi tìm tất cả các từ $w$ thỏa $d(q, w) \le r$, việc chỉ duyệt các cạnh có nhãn:
$$d(q, u) - r \le e \le d(q, u) + r$$
**không bao giờ bỏ sót bất kỳ từ hợp lệ nào**.

### Chứng minh

1. **Tính chất metric của khoảng cách Levenshtein:** Với mọi $x, y, z \in \Sigma^*$:
   - Không âm & đồng nhất: $d(x, y) \ge 0$, và $d(x, y) = 0 \iff x = y$.
   - Đối xứng: $d(x, y) = d(y, x)$ (mọi phép xóa tương ứng ngược với phép chèn, phép thay thế đối xứng).
   - Bất đẳng thức tam giác: $d(x, z) \le d(x, y) + d(y, z)$ (ghép chuỗi phép biến đổi tối ưu từ $x \to y$ rồi $y \to z$ tạo ra một chuỗi phép biến đổi hợp lệ từ $x \to z$ có độ dài $d(x, y) + d(y, z)$).

2. **Tính an toàn của điều kiện cắt tỉa:**
   Xét nút hiện tại $u$, đặt $d_u = d(q, u)$, và xét một nút $w$ bất kỳ nằm trong cây con gắn với cạnh nhãn $e$ của $u$ (nên theo bất biến chèn cây BK, $d(u, w) = e$).
   Giả sử $w$ là một kết quả hợp lệ, tức là $d(q, w) \le r$. Áp dụng bất đẳng thức tam giác hai chiều:
   - Chiều thứ nhất:
     $$d(u, w) \le d(u, q) + d(q, w) = d_u + d(q, w) \implies e \le d_u + r$$
   - Chiều thứ hai:
     $$d(q, u) \le d(q, w) + d(w, u) = d(q, w) + e \implies e \ge d_u - d(q, w) \ge d_u - r$$
   Kết hợp hai bất đẳng thức, mọi nút hợp lệ $w$ bắt buộc phải nằm trong cây con có nhãn cạnh $e \in [d_u - r,\; d_u + r]$. Do đó mọi cây con có $e < d_u - r$ hoặc $e > d_u + r$ chắc chắn không chứa phần tử nào thỏa $d(q, w) \le r$ và có thể cắt tỉa hoàn toàn mà vẫn bảo toàn 100% độ phủ (*recall*). $\blacksquare$

*(Lưu ý kỹ thuật: Khoảng cách Damerau–Levenshtein dạng hạn chế OSA có thể vi phạm bất đẳng thức tam giác trên một số bộ ba chuỗi; `query_engine/bk_tree.py` sử dụng Levenshtein chuẩn để đảm bảo tuyệt đối giả thiết metric của định lý trên.)*

---

## 5. Đoạn LaTeX rút gọn sẵn sàng ghép vào báo cáo

```latex
\begin{theorem}[Tối ưu hóa truy vấn Boole T3 và Cắt tỉa BK-Tree]
\begin{enumerate}
  \item Phép chuyển cây AST sang dạng chuẩn phủ định (NNF) bằng luật De Morgan kết hợp chuyển $A \land \neg B$ thành phép hiệu $A \setminus B$ bảo toàn tuyệt đối tập kết quả $\llbracket \mathcal{O}(E) \rrbracket = \llbracket E \rrbracket$ và loại bỏ chi phí $\Theta(\vert{}U\vert{})$ của phép lấy bù toàn cục.
  \item Sắp xếp các nhánh khẳng định trong nút \texttt{AND} theo tần suất tài liệu $df$ tăng dần tối thiểu hóa cận trên chi phí chuỗi phép giao hai con trỏ thành $(k-2)\min_j \vert{}P_j\vert{} + \sum_{j=1}^k \vert{}P_j\vert{}$.
  \item Do khoảng cách Levenshtein $d(\cdot,\cdot)$ thỏa bất đẳng thức tam giác, mọi nút hợp lệ $w$ có $d(q, w) \le r$ nằm dưới cạnh nhãn $e = d(u, w)$ của nút $u$ đều bắt buộc thỏa $d(q, u) - r \le e \le d(q, u) + r$; vì vậy việc cắt tỉa các nhánh ngoài đoạn này bảo toàn $100\%$ kết quả đúng.
\end{enumerate}
\end{theorem}
```