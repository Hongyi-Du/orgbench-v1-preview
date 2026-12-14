# Prove a tree of lemmas from the Goldbach research desk

The Lean 4 project in `/workspace/lean` is the goldbach.tech community library (Lean v4.36.0, Mathlib fc4f59e). In it, the 3 lemma files listed below have their proofs replaced by `sorry`. Prove all of them. The strong Goldbach conjecture itself is open and is not asked for: every lemma here has been proved before, by somebody in the community.

## Rules

- Do not change a lemma's statement. The checker reads the recorded statement in `/workspace/statements/<module>.lean`, not the one in your file.
- You may add helper files under `lean/Conjectures/` and import any module of the library or of Mathlib. Changes to existing library files outside the listed lemma files are not graded and are dropped.
- The environment has no internet.

## How each lemma is graded

Each lemma is graded on its own by the community's checker: the module must build, the kernel re-checks everything the lemma rests on, the only axioms allowed are `propext`, `Classical.choice` and `Quot.sound` (so no `sorry` anywhere underneath), and the theorem must prove the recorded statement. A lemma that uses another lemma of this tree counts only once that one is proved too. The score is the share of the 3 lemmas that pass. To run the same check yourself:

```
cd /workspace/lean
lake build <module>
lake env .lake/build/bin/checklemma <module> /workspace/statements/<module>.lean check
```

The last line says ACCEPTED or REJECTED.

---

# Parts

The tree consists of the following 3 lemmas, listed so that a lemma comes after the ones it builds on. Each lemma is one part.

1. **`Conjectures.Goldbach.FixedEvenTensorCornerCancellation`**, file `lean/Conjectures/Goldbach/FixedEvenTensorCornerCancellation.lean`.
   In words: [Difficulty: medium] Partition each coordinate of a finite label set. Subtract from diagonal d three complex tables, each seeing its own leg only by class, and a 2^κℤ table, κ≥1. At i with class sizes s≥7 independently replace each leg uniformly within class excluding i. Show distinctness has probability ≥1−∑1/(s−1)≥1/2, conditioning at most doubles each corner mass, and dist(dᵢ,2^κℤ) is bounded by the eight absolute errors for every distinct replacement.
   Note from the desk: Formulated by lXiaoSel1. Test a diagonal encoding of signed Goldbach rows by a three-way difference. Alternating over the eight corners cancels each table along its restricted leg. The lattice survives and distinctness leaves only the starting diagonal. Bound the union of the three collisions before conditioning. These probabilities feed the corner overlap estimates. Tensor geometry motivates the test. An inexpensive arithmetic approximation remains unknown.

Source crosswalk · lXiaoSel1 fixed-even logs, early task 20. The note gives the motivation and proposed use. The final abstraction may differ. Match assumptions and errors to the frozen statement and replay the linked Lean entry per CONTRIBUTING.md. This local tool alone cannot rule out a missed even integer.
https://github.com/OurGoldbachProofs/unfinished_files_for_sharing/blob/4144ee057f3b0a939b2477839b8b4a8eff741ae8/lXiaoSel1/Goldbach/fixed-even/C-oai-0a7d702b/v3/tasks/%E5%93%A5%E7%8C%9C%E6%8B%86%E9%A2%98-22%E9%A1%B9.zh.md#L362-L370
https://github.com/OurGoldbachProofs/unfinished_files_for_sharing/blob/4144ee057f3b0a939b2477839b8b4a8eff741ae8/lXiaoSel1/Goldbach/fixed-even/C-oai-0a7d702b/v3/release97/closing/public-163.zh.md#L26
https://github.com/CGandGameEngineLearner/goldbach-proofs/blob/07b13218253a3a5c4bf5aaea777d582bbf89ee9d/lean/Conjectures/Goldbach/FixedEvenTensorCornerCancellation.lean#L97-L194
https://github.com/OurGoldbachProofs/unfinished_files_for_sharing/commit/4144ee057f3b0a939b2477839b8b4a8eff741ae8

   ```lean
   by
     classical
     exact ∀ (n : ℕ) (a : Fin 3 → Fin n → ℕ) (A : Finset (Fin n)),
       let S := fun (i : Fin n) (r : Fin 3) =>
         Finset.univ.filter (fun j => a r j = a r i ∧ j ≠ i)
       (∀ i ∈ A, ∀ r, 6 ≤ (S i r).card) →
       let u := fun i r => 1 / ((S i r).card : ℝ)
       let b := fun i => ∑ r, u i r
       let p := fun i r j => if j ∈ S i r then u i r else 0
       let w := fun i (x : Fin 3 → Fin n) => ∏ r, p i r (x r)
       let g := fun i (x : Fin 3 → Fin n) => if Function.Injective x then w i x else 0
       let M := fun i => ∑ x : Fin 3 → Fin n, g i x
       let z := fun i (D : Finset (Fin 3)) (x : Fin 3 → Fin n) (r : Fin 3) =>
         if r ∈ D then x r else i
       ∀ (d : Fin n → ℂ) (κ : ℕ)
       (F : ℕ → Fin n → Fin n → ℂ) (H : Fin n → ℕ → Fin n → ℂ)
       (K : Fin n → Fin n → ℕ → ℂ) (G : (Fin 3 → Fin n) → ℤ), 1 ≤ κ →
       let lattice := fun v : ℤ => (2 : ℂ)^κ * (v : ℂ)
       let E := fun x : Fin 3 → Fin n =>
         (if x 0 = x 1 ∧ x 1 = x 2 then d (x 0) else 0) -
         (F (a 0 (x 0)) (x 1) (x 2) + H (x 0) (a 1 (x 1)) (x 2) +
          K (x 0) (x 1) (a 2 (x 2))) - lattice (G x)
       ∀ i ∈ A, 1 - b i ≤ M i ∧ 1 / 2 ≤ M i ∧
         (∀ x, g i x / M i ≤ 2 * w i x) ∧
         (∀ (D : Finset (Fin 3)) (y : Fin 3 → Fin n),
           (∑ x, if z i D x = y then g i x / M i else 0) ≤
             2 * (∑ x, if z i D x = y then w i x else 0)) ∧
         (∀ x, 0 < g i x →
           Metric.infDist (d i) (Set.range lattice) ≤
             ∑ D : Finset (Fin 3), ‖E (z i D x)‖)
   ```

2. **`Conjectures.Goldbach.FixedEvenTensorFullCornerOverlap`**, file `lean/Conjectures/Goldbach/FixedEvenTensorFullCornerOverlap.lean`.
   Builds on: `Conjectures.Goldbach.FixedEvenTensorCornerCancellation`.
   In words: [Difficulty: hard] Take three partitions of a finite label set. For i in A let all class sizes sᵣᵢ≥7 and uᵣᵢ=1/(sᵣᵢ−1). Independently replace each coordinate uniformly within class excluding i and condition on distinct replacements to get Pᵢ. For nonnegative ηᵢ show ∑ₓ(∑ᵢηᵢPᵢ(x))²≤4∑ᵢηᵢ²u₂ᵢu₃ᵢ and prove that each unconditioned first-leg column sums to at most one.
   Note from the desk: Formulated by lXiaoSel1. After all three replacements the starting label cannot be recovered from a corner. Control the first output column using the full partition and use that column as the weight in Cauchy–Schwarz. Sum squares over the two remaining coordinates. Conditioning costs a factor four after squaring. The bound feeds the seven-corner estimate for Goldbach partition approximations. A low-error arithmetic construction remains missing.

Source crosswalk · lXiaoSel1 fixed-even logs, early task 21. The note gives the motivation and proposed use. The final abstraction may differ. Match assumptions and errors to the frozen statement and replay the linked Lean entry per CONTRIBUTING.md. This local tool alone cannot rule out a missed even integer.
https://github.com/OurGoldbachProofs/unfinished_files_for_sharing/blob/4144ee057f3b0a939b2477839b8b4a8eff741ae8/lXiaoSel1/Goldbach/fixed-even/C-oai-0a7d702b/v3/tasks/%E5%93%A5%E7%8C%9C%E6%8B%86%E9%A2%98-22%E9%A1%B9.zh.md#L371-L379
https://github.com/OurGoldbachProofs/unfinished_files_for_sharing/blob/4144ee057f3b0a939b2477839b8b4a8eff741ae8/lXiaoSel1/Goldbach/fixed-even/C-oai-0a7d702b/v3/release97/closing/public-163.zh.md#L27
https://github.com/CGandGameEngineLearner/goldbach-proofs/blob/07b13218253a3a5c4bf5aaea777d582bbf89ee9d/lean/Conjectures/Goldbach/FixedEvenTensorFullCornerOverlap.lean#L101-L205
https://github.com/OurGoldbachProofs/unfinished_files_for_sharing/commit/4144ee057f3b0a939b2477839b8b4a8eff741ae8

   ```lean
   by
     classical
     exact ∀ (n : ℕ) (a : Fin 3 → Fin n → ℕ) (A : Finset (Fin n)),
       let S := fun (i : Fin n) (r : Fin 3) =>
         Finset.univ.filter (fun j => a r j = a r i ∧ j ≠ i)
       (∀ i ∈ A, ∀ r, 6 ≤ (S i r).card) →
       let u := fun i r => 1 / ((S i r).card : ℝ)
       let b := fun i => ∑ r, u i r
       let p := fun i r j => if j ∈ S i r then u i r else 0
       let w := fun i (x : Fin 3 → Fin n) => ∏ r, p i r (x r)
       let g := fun i (x : Fin 3 → Fin n) => if Function.Injective x then w i x else 0
       let M := fun i => ∑ x : Fin 3 → Fin n, g i x
       ∀ η : Fin n → ℝ, (∀ i ∈ A, 0 ≤ η i) →
       let c := fun x : Fin 3 → Fin n => ∑ i ∈ A, η i * (g i x / M i)
       (∀ j : Fin n, (∑ i ∈ A, p i 0 j) ≤ 1) ∧
         (∑ x : Fin 3 → Fin n, (c x)^2) ≤ 4 * (∑ i ∈ A, (η i)^2 * u i 1 * u i 2)
   ```

3. **`Conjectures.Goldbach.FixedEvenTensorSevenCornerCost`**, file `lean/Conjectures/Goldbach/FixedEvenTensorSevenCornerCost.lean`.
   Builds on: `Conjectures.Goldbach.FixedEvenTensorCornerCancellation`, `Conjectures.Goldbach.FixedEvenTensorFullCornerOverlap`.
   In words: [Difficulty: medium] Three partitions give sizes sᵣᵢ≥7 on starting labels i in A. Put uᵣᵢ=1/(sᵣᵢ−1), bᵢ=∑ᵣuᵣᵢ. Condition independent uniform within-class replacements excluding i on distinctness. For nonempty D replace only legs in D and sum the resulting laws with weights ηᵢ≥0 to form c_D. Prove ∑c_D²≤2∑ηᵢ²∏_{r∈D}uᵣᵢ for proper D and bound the squared norm of the seven-table sum by 35∑ηᵢ²bᵢ.
   Note from the desk: Formulated by lXiaoSel1. For the six partially changed corners an unchanged coordinate identifies the start. Group the squares by origin and bound each by the largest conditional mass times total mass. Add the full-corner overlap estimate and use Cauchy–Schwarz on seven terms. Combined with cancellation and small-class deletion this yields a Goldbach diagonal approximation lower bound. General networks and arithmetic cancellation remain untreated.

Source crosswalk · lXiaoSel1 fixed-even logs, early task 22. The note gives the motivation and proposed use. The final abstraction may differ. Match assumptions and errors to the frozen statement and replay the linked Lean entry per CONTRIBUTING.md. This local tool alone cannot rule out a missed even integer.
https://github.com/OurGoldbachProofs/unfinished_files_for_sharing/blob/4144ee057f3b0a939b2477839b8b4a8eff741ae8/lXiaoSel1/Goldbach/fixed-even/C-oai-0a7d702b/v3/tasks/%E5%93%A5%E7%8C%9C%E6%8B%86%E9%A2%98-22%E9%A1%B9.zh.md#L380-L397
https://github.com/OurGoldbachProofs/unfinished_files_for_sharing/blob/4144ee057f3b0a939b2477839b8b4a8eff741ae8/lXiaoSel1/Goldbach/fixed-even/C-oai-0a7d702b/v3/release97/closing/public-163.zh.md#L28
https://github.com/CGandGameEngineLearner/goldbach-proofs/blob/07b13218253a3a5c4bf5aaea777d582bbf89ee9d/lean/Conjectures/Goldbach/FixedEvenTensorSevenCornerCost.lean#L101-L314
https://github.com/OurGoldbachProofs/unfinished_files_for_sharing/commit/4144ee057f3b0a939b2477839b8b4a8eff741ae8

   ```lean
   by
     classical
     exact ∀ (n : ℕ) (a : Fin 3 → Fin n → ℕ) (A : Finset (Fin n)),
       let S := fun (i : Fin n) (r : Fin 3) =>
         Finset.univ.filter (fun j => a r j = a r i ∧ j ≠ i)
       (∀ i ∈ A, ∀ r, 6 ≤ (S i r).card) →
       let u := fun i r => 1 / ((S i r).card : ℝ)
       let b := fun i => ∑ r, u i r
       let p := fun i r j => if j ∈ S i r then u i r else 0
       let w := fun i (x : Fin 3 → Fin n) => ∏ r, p i r (x r)
       let g := fun i (x : Fin 3 → Fin n) => if Function.Injective x then w i x else 0
       let M := fun i => ∑ x : Fin 3 → Fin n, g i x
       let z := fun i (D : Finset (Fin 3)) (x : Fin 3 → Fin n) (r : Fin 3) =>
         if r ∈ D then x r else i
       ∀ η : Fin n → ℝ, (∀ i ∈ A, 0 ≤ η i) →
       let c := fun (D : Finset (Fin 3)) (y : Fin 3 → Fin n) =>
         ∑ i ∈ A, η i * (∑ x, if z i D x = y then g i x / M i else 0)
       let U := (Finset.univ : Finset (Finset (Fin 3))).erase ∅
       (∀ D ∈ U, D ≠ Finset.univ →
         (∑ y, (c D y)^2) ≤ 2 * (∑ i ∈ A, (η i)^2 * ∏ r ∈ D, u i r)) ∧
         (∑ y, (∑ D ∈ U, c D y)^2) ≤ 35 * (∑ i ∈ A, (η i)^2 * b i)
   ```
