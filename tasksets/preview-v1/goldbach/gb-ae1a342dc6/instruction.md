# Prove a tree of lemmas from the Goldbach research desk

The Lean 4 project in `/workspace/lean` is the goldbach.tech community library (Lean v4.36.0, Mathlib fc4f59e). In it, the 4 lemma files listed below have their proofs replaced by `sorry`. Prove all of them. The strong Goldbach conjecture itself is open and is not asked for: every lemma here has been proved before, by somebody in the community.

## Rules

- Do not change a lemma's statement. The checker reads the recorded statement in `/workspace/statements/<module>.lean`, not the one in your file.
- You may add helper files under `lean/Conjectures/` and import any module of the library or of Mathlib. Changes to existing library files outside the listed lemma files are not graded and are dropped.
- The environment has no internet.

## How each lemma is graded

Each lemma is graded on its own by the community's checker: the module must build, the kernel re-checks everything the lemma rests on, the only axioms allowed are `propext`, `Classical.choice` and `Quot.sound` (so no `sorry` anywhere underneath), and the theorem must prove the recorded statement. A lemma that uses another lemma of this tree counts only once that one is proved too. The score is the share of the 4 lemmas that pass. To run the same check yourself:

```
cd /workspace/lean
lake build <module>
lake env .lake/build/bin/checklemma <module> /workspace/statements/<module>.lean check
```

The last line says ACCEPTED or REJECTED.

---

# Parts

The tree consists of the following 4 lemmas, listed so that a lemma comes after the ones it builds on. Each lemma is one part.

1. **`Conjectures.Goldbach.GranvilleWindowRounding`**, file `lean/Conjectures/Goldbach/GranvilleWindowRounding.lean`.
   In words: [Difficulty: hard] Let 10≤H≤X with H integral and F(n)∈[0,1], and let A(n) average F over n+1,…,n+H. For almost every z∈[X,2X], A(⌊z⌋) equals the sum of F from max(1,⌈z⌉) to ⌊z+H⌋ divided by H. On [X,2X], the integral of A(⌊z⌋) and closed integer sum of F, both divided by X, differ by at most (H+5)/(2X). For d∈[0,1], the floor-step integral and closed integer sum of (A−d)², both divided by X, differ by at most 2/X.
   Note from the desk: This step converts the continuous short-window variance for the Granville smooth number problem into an integer second moment. The closed short window agrees with the floor window off integer starts. Decompose the integral into unit cells with two endpoint corrections. Each shift replaces one interval by an equally long one, so boundedness controls its mean error. Exact rational tests include integral and fractional endpoints.

The cited passage provides manuscript context. Use the frozen statement for scope and the main repository for the accepted proof. Arrows show prerequisites and downstream tasks on this route. The PDF opens at the relevant section.
Granville · Formalization notes · lXiaoSel1 · PDF p.4
∅ → L-goldbach-granville-window-rounding → L-goldbach-granville-discrete-variance-bound, L-goldbach-granville-variance-window-adapter
Conjectures.Goldbach.GranvilleWindowRounding
https://github.com/Goldbach-Proofs/granville-smooth-intervals/blob/2ddb40ee5b7756eb9108bd92e940d1b3c9c5531a/FORMALIZATION.md#L31-L40
https://github.com/Goldbach-Proofs/granville-smooth-intervals/blob/2ddb40ee5b7756eb9108bd92e940d1b3c9c5531a/paper/granville.pdf#page=4
https://github.com/Goldbach-Proofs/granville-smooth-intervals/commit/54ee66a4eac984bef7ac5a73679c932d33daf6a9
https://github.com/Goldbach-Proofs/granville-smooth-intervals/blob/c9fb6d1961f9492e5a78340f104bf8b227cb5e5c/Granville.lean#L14-L65
https://github.com/Goldbach-Proofs/granville-smooth-intervals
https://github.com/Goldbach-Proofs/granville-smooth-intervals/blob/2ddb40ee5b7756eb9108bd92e940d1b3c9c5531a/paper/granville.tex#L132-L160
https://github.com/CGandGameEngineLearner/goldbach-proofs/blob/c3b3b6820cd4b2e586081f5af7a152759276d4ac/lean/Conjectures/Goldbach/GranvilleWindowRounding.lean#L88-L180

   ```lean
   by
     classical
     exact ∀ (X : ℝ) (H : ℕ) (F : ℕ → ℝ),
       10 ≤ H → (H : ℝ) ≤ X → (∀ n : ℕ, 0 ≤ F n ∧ F n ≤ 1) →
       let A : ℕ → ℝ := fun n => (1 / (H : ℝ)) *
         Finset.sum (Finset.Icc 1 H) (fun i => F (n + i))
       let D : ℝ := (1 / X) * Finset.sum (Finset.Icc ⌈X⌉₊ ⌊2 * X⌋₊) F
       let C : ℝ → ℝ := fun z => (1 / (H : ℝ)) *
         Finset.sum (Finset.Icc (max 1 ⌈z⌉₊) ⌊z + (H : ℝ)⌋₊) F
       (∀ᵐ z ∂(MeasureTheory.volume.restrict (Set.Icc X (2 * X))), C z = A ⌊z⌋₊) ∧
       |(1 / X) * intervalIntegral (fun z : ℝ => A ⌊z⌋₊)
           X (2 * X) MeasureTheory.volume - D| ≤ ((H : ℝ) + 5) / (2 * X) ∧
       (∀ d : ℝ, 0 ≤ d → d ≤ 1 →
         |(1 / X) * intervalIntegral (fun z : ℝ => (A ⌊z⌋₊ - d) ^ 2)
             X (2 * X) MeasureTheory.volume -
           (1 / X) * Finset.sum (Finset.Icc ⌈X⌉₊ ⌊2 * X⌋₊)
             (fun n => (A n - d) ^ 2)| ≤ 2 / X)
   ```

2. **`Conjectures.Goldbach.GranvilleVarianceWindowAdapter`**, file `lean/Conjectures/Goldbach/GranvilleVarianceWindowAdapter.lean`.
   Builds on: `Conjectures.Goldbach.GranvilleWindowRounding`.
   In words: [Difficulty: hard] Let H∈ℕ, X,t,b∈ℝ, 10≤H≤X, b≥0, F:ℕ→[0,1], J=[X,2X]. Sums use integers and integrals use Lebesgue measure. Set D=∑[J]F(n)/X, C(z)=∑[z,z+H]F(n)/H, A(z)=∑[i=1…H]F(⌊z⌋+i)/H. Let Z(z) be the integral mean of u^(it) on [z,z+H] times ∑[J]F(n)n^(−it)/X. Given C=A a.e. on J and ∫[J]|C−Z|²≤bX, prove A, A² and |A−Z|² integrable on J, |Z|≤D a.e. on J and ∫[J]|A−Z|²/X≤b.
   Note from the desk: The Granville manuscript needs a real second moment from a complex variance input. Bound both phase factors by the triangle inequality and nonnegativity of F. A continuous primitive controls the sliding integral. The floor average is a bounded step function. Use the given almost-everywhere identity and divide the assumed integral bound by X. Tests cover rational windows at t=0 and frequencies of both signs.

The cited passage provides manuscript context. Use the frozen statement for scope and the main repository for the accepted proof. Arrows show prerequisites and downstream tasks on this route. The PDF opens at the relevant section.
Granville · Formalization notes · lXiaoSel1 · PDF p.4
L-goldbach-granville-window-rounding → L-goldbach-granville-variance-window-adapter → L-goldbach-granville-discrete-variance-bound
Conjectures.Goldbach.GranvilleVarianceWindowAdapter
https://github.com/Goldbach-Proofs/granville-smooth-intervals/blob/2ddb40ee5b7756eb9108bd92e940d1b3c9c5531a/FORMALIZATION.md#L31-L40
https://github.com/Goldbach-Proofs/granville-smooth-intervals/blob/2ddb40ee5b7756eb9108bd92e940d1b3c9c5531a/paper/granville.pdf#page=4
https://github.com/Goldbach-Proofs/granville-smooth-intervals/commit/54ee66a4eac984bef7ac5a73679c932d33daf6a9
https://github.com/Goldbach-Proofs/granville-smooth-intervals/blob/c9fb6d1961f9492e5a78340f104bf8b227cb5e5c/Granville.lean#L14-L65
https://github.com/Goldbach-Proofs/granville-smooth-intervals
https://github.com/Goldbach-Proofs/granville-smooth-intervals/blob/2ddb40ee5b7756eb9108bd92e940d1b3c9c5531a/paper/granville.tex#L132-L160
https://github.com/CGandGameEngineLearner/goldbach-proofs/blob/c3b3b6820cd4b2e586081f5af7a152759276d4ac/lean/Conjectures/Goldbach/GranvilleVarianceWindowAdapter.lean#L129-L170

   ```lean
   by
     classical
     exact ∀ (X b t : ℝ) (H : ℕ) (F : ℕ → ℝ),
       10 ≤ H → (H : ℝ) ≤ X → 0 ≤ b →
       (∀ n : ℕ, 0 ≤ F n ∧ F n ≤ 1) →
       let A : ℕ → ℝ := fun n => (1 / (H : ℝ)) *
         Finset.sum (Finset.Icc 1 H) (fun i => F (n + i))
       let D : ℝ := (1 / X) * Finset.sum (Finset.Icc ⌈X⌉₊ ⌊2 * X⌋₊) F
       let Z : ℝ → ℂ := fun z =>
         (((1 / (H : ℝ) : ℝ) : ℂ) * intervalIntegral (fun u : ℝ =>
           Complex.exp (((t * Real.log u : ℝ) : ℂ) * Complex.I))
             z (z + (H : ℝ)) MeasureTheory.volume) *
         (((1 / X : ℝ) : ℂ) * Finset.sum (Finset.Icc (max 1 ⌈X⌉₊) ⌊2 * X⌋₊) (fun n : ℕ =>
           (F n : ℂ) * Complex.exp (((-t * Real.log (n : ℝ) : ℝ) : ℂ) * Complex.I)))
       let C : ℝ → ℝ := fun z => (1 / (H : ℝ)) *
         Finset.sum (Finset.Icc (max 1 ⌈z⌉₊) ⌊z + (H : ℝ)⌋₊) F
       (∀ᵐ z ∂(MeasureTheory.volume.restrict (Set.Icc X (2 * X))), C z = A ⌊z⌋₊) →
       intervalIntegral (fun z : ℝ =>
         ‖((1 / (H : ℝ) : ℝ) : ℂ) * Finset.sum (Finset.Icc (max 1 ⌈z⌉₊) ⌊z + (H : ℝ)⌋₊)
           (fun n : ℕ => (F n : ℂ)) - Z z‖ ^ 2)
         X (2 * X) MeasureTheory.volume ≤ b * X →
       IntervalIntegrable (fun z : ℝ => A ⌊z⌋₊) MeasureTheory.volume X (2 * X) ∧
       IntervalIntegrable (fun z : ℝ => (A ⌊z⌋₊) ^ 2) MeasureTheory.volume X (2 * X) ∧
       IntervalIntegrable (fun z : ℝ => ‖(A ⌊z⌋₊ : ℂ) - Z z‖ ^ 2)
         MeasureTheory.volume X (2 * X) ∧
       (∀ᵐ z ∂(MeasureTheory.volume.restrict (Set.Icc X (2 * X))), ‖Z z‖ ≤ D) ∧
       (1 / X) * intervalIntegral (fun z : ℝ => ‖(A ⌊z⌋₊ : ℂ) - Z z‖ ^ 2)
         X (2 * X) MeasureTheory.volume ≤ b
   ```

3. **`Conjectures.Goldbach.GranvilleVarianceComparison`**, file `lean/Conjectures/Goldbach/GranvilleVarianceComparison.lean`.
   In words: [Difficulty: medium] Let X>0 and D,b,e≥0. On [X,2X] use integration divided by X. Let A be real and Z complex, with A, A² and |A−Z|² integrable. Suppose |Z|≤D almost everywhere, the mean of |A−Z|² is at most b, and the mean of A differs from D by at most e. Then the mean of (A−D)² is at most 2D√b+b+2De.
   Note from the desk: This comparison supplies the zero frequency variance step for the Granville smooth number problem. Normalize Lebesgue measure to mass one. Use Cauchy–Schwarz on the error and integrate the squared triangle inequality to bound the real second moment. Expanding about D uses the bound on the mean. Exact rational tests cover nonzero imaginary parts, signed real data, zero error and equality.

The cited passage provides manuscript context. Use the frozen statement for scope and the main repository for the accepted proof. Arrows show prerequisites and downstream tasks on this route. The PDF opens at the relevant section.
Granville · Formalization notes · lXiaoSel1 · PDF p.4
∅ → L-goldbach-granville-variance-comparison → L-goldbach-granville-discrete-variance-bound
Conjectures.Goldbach.GranvilleVarianceComparison
https://github.com/Goldbach-Proofs/granville-smooth-intervals/blob/2ddb40ee5b7756eb9108bd92e940d1b3c9c5531a/FORMALIZATION.md#L31-L40
https://github.com/Goldbach-Proofs/granville-smooth-intervals/blob/2ddb40ee5b7756eb9108bd92e940d1b3c9c5531a/paper/granville.pdf#page=4
https://github.com/Goldbach-Proofs/granville-smooth-intervals/commit/54ee66a4eac984bef7ac5a73679c932d33daf6a9
https://github.com/Goldbach-Proofs/granville-smooth-intervals/blob/c9fb6d1961f9492e5a78340f104bf8b227cb5e5c/Granville.lean#L14-L65
https://github.com/Goldbach-Proofs/granville-smooth-intervals
https://github.com/Goldbach-Proofs/granville-smooth-intervals/blob/2ddb40ee5b7756eb9108bd92e940d1b3c9c5531a/paper/granville.tex#L132-L160
https://github.com/CGandGameEngineLearner/goldbach-proofs/blob/c3b3b6820cd4b2e586081f5af7a152759276d4ac/lean/Conjectures/Goldbach/GranvilleVarianceComparison.lean#L17-L72

   ```lean
   by
     classical
     exact ∀ (X D b e : ℝ) (A : ℝ → ℝ) (Z : ℝ → ℂ),
       0 < X → 0 ≤ D → 0 ≤ b → 0 ≤ e →
       IntervalIntegrable A MeasureTheory.volume X (2 * X) →
       IntervalIntegrable (fun z : ℝ => A z ^ 2) MeasureTheory.volume X (2 * X) →
       IntervalIntegrable (fun z : ℝ => ‖(A z : ℂ) - Z z‖ ^ 2)
         MeasureTheory.volume X (2 * X) →
       (∀ᵐ z ∂(MeasureTheory.volume.restrict (Set.Icc X (2 * X))), ‖Z z‖ ≤ D) →
       (1 / X) * intervalIntegral (fun z : ℝ => ‖(A z : ℂ) - Z z‖ ^ 2)
         X (2 * X) MeasureTheory.volume ≤ b →
       |(1 / X) * intervalIntegral A X (2 * X) MeasureTheory.volume - D| ≤ e →
       (1 / X) * intervalIntegral (fun z : ℝ => (A z - D) ^ 2)
         X (2 * X) MeasureTheory.volume ≤ 2 * D * Real.sqrt b + b + 2 * D * e
   ```

4. **`Conjectures.Goldbach.GranvilleDiscreteVarianceBound`**, file `lean/Conjectures/Goldbach/GranvilleDiscreteVarianceBound.lean`.
   Builds on: `Conjectures.Goldbach.GranvilleVarianceComparison`, `Conjectures.Goldbach.GranvilleWindowRounding`, `Conjectures.Goldbach.GranvilleVarianceWindowAdapter`.
   In words: [Difficulty: hard] Let H∈ℕ, X,t,b∈ℝ, 10≤H≤X, b≥0, d∈[0,1], F:ℕ→[0,1], J=[X,2X]. Sums use integers and integrals use Lebesgue measure. Set D=∑[J]F(n)/X, A(n)=∑[i=1…H]F(n+i)/H, C(z)=∑[z,z+H]F(n)/H. Let Z(z) be the integral mean of u^(it) on [z,z+H] times ∑[J]F(n)n^(−it)/X. If ∫[J]|C−Z|²≤bX, prove ∑[J](A(n)−d)²/X≤4D√b+2b+2D(H+5)/X+2(D−d)²+2/X.
   Note from the desk: This finite zero-frequency estimate for the Granville manuscript uses the window identity, model bound and variance comparison. The mean error is at most (H+5)/(2X). Recenter from D to d before charging two endpoint cells at cost 2/X. Rational tests include D above one, zero error and fractional endpoints. A separate density limit is required to control the remaining long-mean error.

The cited passage provides manuscript context. Use the frozen statement for scope and the main repository for the accepted proof. Arrows show prerequisites and downstream tasks on this route. The PDF opens at the relevant section.
Granville · Formalization notes · lXiaoSel1 · PDF p.4
L-goldbach-granville-variance-comparison, L-goldbach-granville-window-rounding, L-goldbach-granville-variance-window-adapter → L-goldbach-granville-discrete-variance-bound → ∅
Conjectures.Goldbach.GranvilleDiscreteVarianceBound
https://github.com/Goldbach-Proofs/granville-smooth-intervals/blob/2ddb40ee5b7756eb9108bd92e940d1b3c9c5531a/FORMALIZATION.md#L31-L40
https://github.com/Goldbach-Proofs/granville-smooth-intervals/blob/2ddb40ee5b7756eb9108bd92e940d1b3c9c5531a/paper/granville.pdf#page=4
https://github.com/Goldbach-Proofs/granville-smooth-intervals/commit/54ee66a4eac984bef7ac5a73679c932d33daf6a9
https://github.com/Goldbach-Proofs/granville-smooth-intervals/blob/c9fb6d1961f9492e5a78340f104bf8b227cb5e5c/Granville.lean#L14-L65
https://github.com/Goldbach-Proofs/granville-smooth-intervals
https://github.com/Goldbach-Proofs/granville-smooth-intervals/blob/2ddb40ee5b7756eb9108bd92e940d1b3c9c5531a/paper/granville.tex#L132-L160
https://github.com/CGandGameEngineLearner/goldbach-proofs/blob/c3b3b6820cd4b2e586081f5af7a152759276d4ac/lean/Conjectures/Goldbach/GranvilleDiscreteVarianceBound.lean#L463-L504

   ```lean
   by
     classical
     exact ∀ (X b t d : ℝ) (H : ℕ) (F : ℕ → ℝ),
       0 ≤ d → d ≤ 1 →
       10 ≤ H → (H : ℝ) ≤ X → 0 ≤ b →
       (∀ n : ℕ, 0 ≤ F n ∧ F n ≤ 1) →
       let A : ℕ → ℝ := fun n => (1 / (H : ℝ)) *
         Finset.sum (Finset.Icc 1 H) (fun i => F (n + i))
       let D : ℝ := (1 / X) * Finset.sum (Finset.Icc ⌈X⌉₊ ⌊2 * X⌋₊) F
       let Z : ℝ → ℂ := fun z =>
         (((1 / (H : ℝ) : ℝ) : ℂ) * intervalIntegral (fun u : ℝ =>
           Complex.exp (((t * Real.log u : ℝ) : ℂ) * Complex.I))
             z (z + (H : ℝ)) MeasureTheory.volume) *
         (((1 / X : ℝ) : ℂ) * Finset.sum (Finset.Icc (max 1 ⌈X⌉₊) ⌊2 * X⌋₊) (fun n : ℕ =>
           (F n : ℂ) * Complex.exp (((-t * Real.log (n : ℝ) : ℝ) : ℂ) * Complex.I)))
       intervalIntegral (fun z : ℝ =>
         ‖((1 / (H : ℝ) : ℝ) : ℂ) * Finset.sum (Finset.Icc (max 1 ⌈z⌉₊) ⌊z + (H : ℝ)⌋₊)
           (fun n : ℕ => (F n : ℂ)) - Z z‖ ^ 2)
         X (2 * X) MeasureTheory.volume ≤ b * X →
       (1 / X) * Finset.sum (Finset.Icc ⌈X⌉₊ ⌊2 * X⌋₊)
         (fun n => (A n - d) ^ 2) ≤
         4 * D * Real.sqrt b + 2 * b + 2 * D * ((H : ℝ) + 5) / X +
           2 * (D - d) ^ 2 + 2 / X
   ```
