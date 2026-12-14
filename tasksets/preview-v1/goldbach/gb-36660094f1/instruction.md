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

1. **`Conjectures.Goldbach.FixedEvenCauchyPowersCancellation`**, file `lean/Conjectures/Goldbach/FixedEvenCauchyPowersCancellation.lean`.
   In words: [Difficulty: medium] Let h be nonnegative, bounded, measurable and compactly supported on the real line. Put Pδ(u)=π⁻¹∫ h(v)/(δ+i(u−v))dv and Aδ=exp(−Pδ). Fix δ>0. Prove that Pδ raised to any integer power j≥2 is integrable with integral zero. Also prove that |Aδ(u)−1+Pδ(u)|≤C|Pδ(u)|² for some nonnegative C independent of u.
   Note from the desk: Formulated by lXiaoSel1. The Goldbach ratios route must reduce the real part of an exponential integral to the mass of h. The poles lie above the real axis. Close the contour below and use compact support for inverse-distance decay. A quadratic majorant controls the exponential remainder when integrating the series. The linear real part and the one-sided energy come next. Estimating the prime error is still open.

Source crosswalk · lXiaoSel1 fixed-even logs, early task 3. The note gives the motivation and proposed use. The final abstraction may differ. Match assumptions and errors to the frozen statement and replay the linked Lean entry per CONTRIBUTING.md. This local tool alone cannot rule out a missed even integer.
https://github.com/OurGoldbachProofs/unfinished_files_for_sharing/blob/4144ee057f3b0a939b2477839b8b4a8eff741ae8/lXiaoSel1/Goldbach/fixed-even/C-oai-0a7d702b/v3/tasks/%E5%93%A5%E7%8C%9C%E6%8B%86%E9%A2%98-22%E9%A1%B9.zh.md#L64-L67
https://github.com/OurGoldbachProofs/unfinished_files_for_sharing/blob/4144ee057f3b0a939b2477839b8b4a8eff741ae8/lXiaoSel1/Goldbach/fixed-even/C-oai-0a7d702b/v3/release97/closing/public-163.zh.md#L9
https://github.com/CGandGameEngineLearner/goldbach-proofs/blob/07b13218253a3a5c4bf5aaea777d582bbf89ee9d/lean/Conjectures/Goldbach/FixedEvenCauchyPowersCancellation.lean#L187-L244
https://github.com/OurGoldbachProofs/unfinished_files_for_sharing/commit/4144ee057f3b0a939b2477839b8b4a8eff741ae8

   ```lean
   by
     classical
     exact ∀ (h : ℝ → ℝ), Measurable h → HasCompactSupport h →
       (∀ v, 0 ≤ h v) → (∃ M : ℝ, ∀ v, h v ≤ M) →
       let P : ℝ → ℝ → ℂ := fun δ u =>
         (∫ v : ℝ, (h v : ℂ) / ((δ : ℂ) + Complex.I * ((u - v : ℝ) : ℂ))) / (Real.pi : ℂ)
       let A : ℝ → ℝ → ℂ := fun δ u => Complex.exp (-P δ u)
       ∀ δ : ℝ, 0 < δ →
       (∀ j : ℕ, 2 ≤ j → MeasureTheory.Integrable (fun u => P δ u ^ j) ∧
         (∫ u : ℝ, P δ u ^ j) = 0) ∧
       (∃ C : ℝ, 0 ≤ C ∧ ∀ u : ℝ, ‖A δ u - 1 + P δ u‖ ≤ C * ‖P δ u‖ ^ 2)
   ```

2. **`Conjectures.Goldbach.FixedEvenCausalExponentialTransform`**, file `lean/Conjectures/Goldbach/FixedEvenCausalExponentialTransform.lean`.
   In words: [Difficulty: medium] Let h be nonnegative, bounded, measurable and compactly supported on the real line. Put Pδ(u)=π⁻¹∫ h(v)/(δ+i(u−v))dv and Aδ=exp(−Pδ). For every δ>0 construct a function a in L¹ and L² that vanishes at every negative time and satisfies Aδ(u)−1=∫₀^∞ a(t)exp(−iut)dt for every real frequency u.
   Note from the desk: Formulated by lXiaoSel1. The Goldbach ratios argument only has energy at positive times. Start with p(t)=exp(−δt)∫h(v)exp(ivt)dv/π on t≥0 and zero elsewhere. Expand the exponential in convolution powers and apply Young inequalities in both norms. This supplies the transform for the Plancherel step. A uniform bound as δ shrinks and an arithmetic estimate on the actual error remain necessary.

Source crosswalk · lXiaoSel1 fixed-even logs, early task 2. The note gives the motivation and proposed use. The final abstraction may differ. Match assumptions and errors to the frozen statement and replay the linked Lean entry per CONTRIBUTING.md. This local tool alone cannot rule out a missed even integer.
https://github.com/OurGoldbachProofs/unfinished_files_for_sharing/blob/4144ee057f3b0a939b2477839b8b4a8eff741ae8/lXiaoSel1/Goldbach/fixed-even/C-oai-0a7d702b/v3/tasks/%E5%93%A5%E7%8C%9C%E6%8B%86%E9%A2%98-22%E9%A1%B9.zh.md#L56-L61
https://github.com/OurGoldbachProofs/unfinished_files_for_sharing/blob/4144ee057f3b0a939b2477839b8b4a8eff741ae8/lXiaoSel1/Goldbach/fixed-even/C-oai-0a7d702b/v3/release97/closing/public-163.zh.md#L8
https://github.com/CGandGameEngineLearner/goldbach-proofs/blob/07b13218253a3a5c4bf5aaea777d582bbf89ee9d/lean/Conjectures/Goldbach/FixedEvenCausalExponentialTransform.lean#L200-L236
https://github.com/OurGoldbachProofs/unfinished_files_for_sharing/commit/4144ee057f3b0a939b2477839b8b4a8eff741ae8

   ```lean
   by
     classical
     exact ∀ (h : ℝ → ℝ), Measurable h → HasCompactSupport h →
       (∀ v, 0 ≤ h v) → (∃ M : ℝ, ∀ v, h v ≤ M) →
       let P : ℝ → ℝ → ℂ := fun δ u =>
         (∫ v : ℝ, (h v : ℂ) / ((δ : ℂ) + Complex.I * ((u - v : ℝ) : ℂ))) / (Real.pi : ℂ)
       let A : ℝ → ℝ → ℂ := fun δ u => Complex.exp (-P δ u)
       ∀ δ : ℝ, 0 < δ → ∃ a : ℝ → ℂ,
         MeasureTheory.Integrable a ∧ MeasureTheory.Integrable (fun t => ‖a t‖ ^ 2) ∧
         (∀ t : ℝ, t < 0 → a t = 0) ∧
         (∀ u : ℝ, A δ u - 1 =
           ∫ t in Set.Ici (0 : ℝ), a t * Complex.exp (-Complex.I * ((u * t : ℝ) : ℂ)))
   ```

3. **`Conjectures.Goldbach.FixedEvenCausalEnergyUniform`**, file `lean/Conjectures/Goldbach/FixedEvenCausalEnergyUniform.lean`.
   Builds on: `Conjectures.Goldbach.FixedEvenCausalExponentialTransform`, `Conjectures.Goldbach.FixedEvenCauchyPowersCancellation`.
   In words: [Difficulty: medium] Let h be nonnegative, bounded, measurable and compactly supported on the real line. Put Pδ(u)=π⁻¹∫ h(v)/(δ+i(u−v))dv and Aδ=exp(−Pδ). Let δ>0 and let a in L¹ and L² vanish on negative times, with ∫₀^∞a(t)exp(−iut)dt=Aδ(u)−1 for every u. Show that Re(1−Aδ) is integrable with integral ∫h and that ∫|a|²≤(∫h)/π uniformly in δ.
   Note from the desk: Formulated by lXiaoSel1. This bounds the cost of changing the frequency weight in the Goldbach ratios argument. Integrate the linear real part using the Poisson mass and cancel all higher powers. Use |1−Aδ|²≤2Re(1−Aδ) and the Plancherel factor 2π for this convention. Boundary convergence, Fubini and Cauchy–Schwarz then yield the one-sided estimate. The logarithmic cost for actual primes remains to be bounded.

Source crosswalk · lXiaoSel1 fixed-even logs, early task 4. The note gives the motivation and proposed use. The final abstraction may differ. Match assumptions and errors to the frozen statement and replay the linked Lean entry per CONTRIBUTING.md. This local tool alone cannot rule out a missed even integer.
https://github.com/OurGoldbachProofs/unfinished_files_for_sharing/blob/4144ee057f3b0a939b2477839b8b4a8eff741ae8/lXiaoSel1/Goldbach/fixed-even/C-oai-0a7d702b/v3/tasks/%E5%93%A5%E7%8C%9C%E6%8B%86%E9%A2%98-22%E9%A1%B9.zh.md#L66-L67
https://github.com/OurGoldbachProofs/unfinished_files_for_sharing/blob/4144ee057f3b0a939b2477839b8b4a8eff741ae8/lXiaoSel1/Goldbach/fixed-even/C-oai-0a7d702b/v3/release97/closing/public-163.zh.md#L10
https://github.com/CGandGameEngineLearner/goldbach-proofs/blob/07b13218253a3a5c4bf5aaea777d582bbf89ee9d/lean/Conjectures/Goldbach/FixedEvenCausalEnergyUniform.lean#L246-L454
https://github.com/OurGoldbachProofs/unfinished_files_for_sharing/commit/4144ee057f3b0a939b2477839b8b4a8eff741ae8

   ```lean
   by
     classical
     exact ∀ (h : ℝ → ℝ), Measurable h → HasCompactSupport h →
       (∀ v, 0 ≤ h v) → (∃ M : ℝ, ∀ v, h v ≤ M) →
       let P : ℝ → ℝ → ℂ := fun δ u =>
         (∫ v : ℝ, (h v : ℂ) / ((δ : ℂ) + Complex.I * ((u - v : ℝ) : ℂ))) / (Real.pi : ℂ)
       let A : ℝ → ℝ → ℂ := fun δ u => Complex.exp (-P δ u)
       ∀ δ : ℝ, 0 < δ → ∀ a : ℝ → ℂ,
       (MeasureTheory.Integrable a ∧ MeasureTheory.Integrable (fun t => ‖a t‖ ^ 2) ∧
         (∀ t : ℝ, t < 0 → a t = 0) ∧
         (∀ u : ℝ, A δ u - 1 =
           ∫ t in Set.Ici (0 : ℝ), a t * Complex.exp (-Complex.I * ((u * t : ℝ) : ℂ)))) →
       MeasureTheory.Integrable (fun u => (1 - A δ u).re) ∧
       (∫ u : ℝ, (1 - A δ u).re) = (∫ v : ℝ, h v) ∧
       (∫ t : ℝ, ‖a t‖ ^ 2) ≤ (∫ v : ℝ, h v) / Real.pi
   ```
