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

1. **`Conjectures.Goldbach.FixedEvenMovingMellinEnvelope`**, file `lean/Conjectures/Goldbach/FixedEvenMovingMellinEnvelope.lean`.
   In words: [Difficulty: hard] For the displayed centered window and its self-convolution F_B assume the K₀ identity and derivative estimates from the 0.77 shift. Prove Mellin decay exp(−0.8exp(|x|−B)) uniformly for 0≤σ≤1.02. For c>0, A≥0 bound the L¹ plus supremum norm of (1+|x|)^A exp(π|x|/2−c exp(|x|−B)) by a constant times (1+B)^A exp(πB/2). Bound every logarithmic radial derivative of F_B by a polynomial in 1+B times min(v^3.08,v^(−2.04)).
   Note from the desk: Formulated by lXiaoSel1. Growing Goldbach windows require constants uniform in B. Split the Bessel integral at argument real part one, using cos(0.52)>0.8 and the moment normalization. Translate |x| by B for the gamma envelope. Rescale the self-convolution to the unit interval and split at the midpoint for derivatives. These estimates feed fixed-frequency correction and truncation. Arithmetic cancellation in the actual ratios remains missing.

Source crosswalk · lXiaoSel1 fixed-even logs, early task 24. The note gives the motivation and proposed use. The final abstraction may differ. Match assumptions and errors to the frozen statement and replay the linked Lean entry per CONTRIBUTING.md. This local tool alone cannot rule out a missed even integer.
https://github.com/OurGoldbachProofs/unfinished_files_for_sharing/blob/4144ee057f3b0a939b2477839b8b4a8eff741ae8/lXiaoSel1/Goldbach/fixed-even/C-oai-0a7d702b/v3/tasks/%E5%B7%A5%E5%85%B7%E6%8B%86%E9%A2%98-%E7%AC%AC%E4%BA%8C%E6%89%B9.zh.md#L42-L51
https://github.com/OurGoldbachProofs/unfinished_files_for_sharing/blob/4144ee057f3b0a939b2477839b8b4a8eff741ae8/lXiaoSel1/Goldbach/fixed-even/C-oai-0a7d702b/v3/release97/closing/public-163.zh.md#L30
https://github.com/CGandGameEngineLearner/goldbach-proofs/blob/07b13218253a3a5c4bf5aaea777d582bbf89ee9d/lean/Conjectures/Goldbach/FixedEvenMovingMellinEnvelope.lean#L827-L859
https://github.com/OurGoldbachProofs/unfinished_files_for_sharing/commit/4144ee057f3b0a939b2477839b8b4a8eff741ae8

   ```lean
   by
     classical
     exact let h := fun B t : ℝ => Real.exp (-Real.exp (-B) * Real.cosh (2*t))
       let g := fun B y : ℝ =>
         (∫ t : ℝ, h B t * Real.cos (t*y)) / (2*Real.pi)
       let M := fun B : ℝ => ∫ y : ℝ, Real.exp (y/2) * (g B y)^2
       let W : ℝ → ℝ → ℝ := fun B v : ℝ => if 0 < v then
         Real.rpow (2*v) (-1/2) * (g B (Real.log (2*v)))^2 / ((1/2)*M B) else 0
       let F : ℝ → ℝ → ℝ := fun B v : ℝ => ∫ x : ℝ, W B x * W B (v-x)
       let exp := Complex.exp
       let K := fun z : ℂ => ∫ t in Set.Ici (0 : ℝ), exp (-z * Real.cosh t)
       let S := fun (B : ℝ) (s : ℂ) =>
         ∫ v in Set.Ioi (0 : ℝ), (W B v : ℂ) * exp ((s-1) * Real.log v)
       (∀ B : ℝ, 1 ≤ B → ∀ s : ℂ, 0 ≤ s.re → s.re ≤ 1.02 →
         S B s = exp ((1-s) * Real.log 2) *
           K (2 * (Real.exp (-B) : ℂ) * Complex.cos (s-1/2)) / ((2*Real.pi*M B : ℝ) : ℂ)) →
       (∀ B : ℝ, 1 ≤ B → ∀ j : ℕ, ContDiff ℝ j (g B)) →
       (∀ j : ℕ, ∃ C : ℝ, 0 < C ∧ ∀ B y : ℝ, 1 ≤ B →
         |iteratedDeriv j (g B) y| ≤ C*(1+B)^(j+1)*Real.exp (-0.77*|y|)) →
       (∃ C : ℝ, 0 < C ∧ ∀ B σ x : ℝ, 1 ≤ B → 0 ≤ σ → σ ≤ 1.02 →
         ‖S B ((σ : ℂ) + Complex.I*x)‖ ≤ C*Real.exp (-0.8*Real.exp (|x|-B))) ∧
       (∀ c A : ℝ, 0 < c → 0 ≤ A → ∃ C : ℝ, 0 < C ∧ ∀ B : ℝ, 1 ≤ B →
         let R := fun x : ℝ => Real.rpow (1+|x|) A *
           Real.exp (Real.pi*|x|/2 - c*Real.exp (|x|-B))
         MeasureTheory.Integrable R ∧
         ∀ x : ℝ, (∫ y : ℝ, R y) + R x ≤ C*Real.rpow (1+B) A*Real.exp (Real.pi*B/2)) ∧
       (∀ j : ℕ, ∃ (C : ℝ) (d : ℕ), 0 < C ∧ ∀ B v : ℝ, 1 ≤ B → 0 < v →
         |iteratedDeriv j (fun t : ℝ => F B (Real.exp t)) (Real.log v)| ≤
           C*(1+B)^d * min (Real.rpow v 3.08) (Real.rpow v (-2.04)))
   ```

2. **`Conjectures.Goldbach.FixedEvenMovingFixedFrequencyCorrection`**, file `lean/Conjectures/Goldbach/FixedEvenMovingFixedFrequencyCorrection.lean`.
   Builds on: `Conjectures.Goldbach.FixedEvenMovingMellinEnvelope`.
   In words: [Difficulty: hard] Set L=log N, B=log L, T=B+log(100B), z=2/L+iu and fix s+t=1+z. Given regular numerator coefficients, primitive projection envelopes at the shifted endpoint and initial bounds on three kernels, shift t from 1/2+1/L to 1+1/L. Prove determinant nonvanishing, a simple reciprocal-gamma zero at one and O(L²) progression bounds. Prove the stated L¹ and supremum bounds for full correction and all box errors.
   Note from the desk: Formulated by lXiaoSel1. Differentiate first, then fix total frequency in the Goldbach ratios identity. Move only the logarithmic derivative variable. Under primitive Dirichlet GRH take conductor-divisor pairs S with size N^o(1), fixed r and bounded C,D. Extract L^(−50) outside the original box before applying the moving envelopes. The bounds N^(−1+o(1)) and L^(−46+π+o(1)) feed exceptional-measure estimates. Reverse control remains open.

Source crosswalk · lXiaoSel1 fixed-even logs, early task 25. The note gives the motivation and proposed use. The final abstraction may differ. Match assumptions and errors to the frozen statement and replay the linked Lean entry per CONTRIBUTING.md. This local tool alone cannot rule out a missed even integer.
https://github.com/OurGoldbachProofs/unfinished_files_for_sharing/blob/4144ee057f3b0a939b2477839b8b4a8eff741ae8/lXiaoSel1/Goldbach/fixed-even/C-oai-0a7d702b/v3/tasks/%E5%B7%A5%E5%85%B7%E6%8B%86%E9%A2%98-%E7%AC%AC%E4%BA%8C%E6%89%B9.zh.md#L52-L57
https://github.com/OurGoldbachProofs/unfinished_files_for_sharing/blob/4144ee057f3b0a939b2477839b8b4a8eff741ae8/lXiaoSel1/Goldbach/fixed-even/C-oai-0a7d702b/v3/release97/closing/public-163.zh.md#L31
https://github.com/CGandGameEngineLearner/goldbach-proofs/blob/07b13218253a3a5c4bf5aaea777d582bbf89ee9d/lean/Conjectures/Goldbach/FixedEvenMovingFixedFrequencyCorrection.lean#L703-L766
https://github.com/OurGoldbachProofs/unfinished_files_for_sharing/commit/4144ee057f3b0a939b2477839b8b4a8eff741ae8

   ```lean
   by
     classical
     exact ∀ A : ℝ, 0 ≤ A → ∃ K : ℝ, 0 < K ∧
       ∀ (L C D r : ℝ) (S : Finset (ℕ × ℕ))
         (a b c : ℝ → ℂ → ℂ) (U V : ℝ → ℝ → ℂ),
       3 ≤ L → 0 ≤ C → 0 ≤ D → 0 ≤ r → (∀ i ∈ S, 1 ≤ i.2) →
       let N := Real.exp L
       let B := Real.log L
       let T := B + Real.log (100*B)
       let α := 2/L
       let lo := 1/2+1/L
       let hi := 1+1/L
       let line := fun σ x : ℝ => (σ : ℂ)+Complex.I*x
       let R := fun h x : ℝ => Real.rpow (1+|x|) A *
         Real.exp (Real.pi*|x|/2 - h*Real.exp (|x|-B))
       let W := Real.rpow (1+B) (2*A) * Real.rpow L Real.pi
       let m := fun (d j : ℕ) =>
         if (j+2)%d = 1%d ∨ (j+3)%d = 0 then
           Real.log ((j : ℝ)+2) / Real.rpow ((j : ℝ)+2) (1+1/L) else 0
       let P := fun d => (Nat.totient d : ℝ) * ∑' j, m d j
       let inv := fun t : ℂ => (Complex.Gamma ((1-t)/2))⁻¹
       let det := fun (u : ℝ) (t : ℂ) =>
         let z := line α u;
         -4 * Complex.exp ((-1-z)*Real.log (2*Real.pi)) * Complex.Gamma (1+z-t) *
           Complex.Gamma t * Complex.sin ((Real.pi : ℂ)*z/2)
       let Y := fun (u : ℝ) (t : ℂ) =>
         (a u t * inv t + b u t * deriv inv t + c u t) / det u t
       (∀ u : ℝ, ∀ t : ℂ, lo ≤ t.re → t.re ≤ hi →
         DifferentiableAt ℂ (a u) t ∧ DifferentiableAt ℂ (b u) t ∧
         DifferentiableAt ℂ (c u) t) →
       (∀ u : ℝ, ∃ H : ℝ, ∀ t : ℂ, lo ≤ t.re → t.re ≤ hi →
         ‖Y u t‖ ≤ H/(1+t.im^2)) →
       (∀ u x : ℝ,
         ‖Y u (line hi x)‖ ≤ D*Real.rpow L r / N *
           (∑ i ∈ S, P i.2) * R 0.3 x * R 0.3 (u-x)) →
       let J := fun u x : ℝ => Y u (line lo x)
       let group := ({U,V,J} : Finset (ℝ → ℝ → ℂ))
       (∀ f ∈ group, Measurable (Function.uncurry f) ∧
         ∀ u x : ℝ, ‖f u x‖ ≤ C*L^4*R 0.8 x*R 0.8 (u-x)) →
       let full := fun (f : ℝ → ℝ → ℂ) (u : ℝ) => ∫ x : ℝ, f u x
       let cut := fun (f : ℝ → ℝ → ℂ) (u : ℝ) =>
         ∫ x in {x : ℝ | |x| ≤ T ∧ |u-x| ≤ T}, f u x
       let small := fun (g : ℝ → ℂ) (w : ℝ) =>
         MeasureTheory.Integrable g ∧ (∫ u, ‖g u‖) ≤ w ∧ ∀ u, ‖g u‖ ≤ w
       inv 1 = 0 ∧ deriv inv 1 = -1/2 ∧
       (∀ u : ℝ, ∀ t : ℂ, lo ≤ t.re → t.re ≤ hi → det u t ≠ 0) ∧
       (∀ d : ℕ, 1 ≤ d → Summable (m d) ∧ P d ≤ K*L^2) ∧
       small (full J) (K*D*Real.rpow L (r+2)*S.card*W/N) ∧
       (∀ f ∈ group, small (fun u => full f u - cut f u) (K*C*Real.rpow L (-46)*W))
   ```

3. **`Conjectures.Goldbach.FixedEvenMovingWeightedExceptionalMeasure`**, file `lean/Conjectures/Goldbach/FixedEvenMovingWeightedExceptionalMeasure.lean`.
   Builds on: `Conjectures.Goldbach.FixedEvenMovingFixedFrequencyCorrection`.
   In words: [Difficulty: medium] Integrate on x+y=u inside [−T,T]². Let f be the nonnegative-weighted sum of actual sections minus a model section plus G. Bound actual kernels by products with each L¹ norm ≤H, the model by C and the L¹ norm of G supported in [−2T,2T] by D. Set Z=(1+u²)|f| and E={Z>1}. Prove ∫Z≤K=(1+4T²)[H²∑μ+4T²C+D] and ∫log⁺Z≤|E|log(max(1,K))+1/e, including null E.
   Note from the desk: Formulated by lXiaoSel1. For fixed even N put L=log N, T of order log L and H of order (1+T)L log L. Use bounded total weight, C≤L^(2+o(1)) and the correction estimate D=o(1). Return to the square and apply Jensen with −m log m≤1/e. Thus K≤L^(2+o(1)). Combined with the logarithmic lower bound 20/9 on misses this gives limiting lower bound 10/9 for exceptional measure. A uniform strict upper bound below 10/9 is still needed.

Source crosswalk · lXiaoSel1 fixed-even logs, early task 26. The note gives the motivation and proposed use. The final abstraction may differ. Match assumptions and errors to the frozen statement and replay the linked Lean entry per CONTRIBUTING.md. This local tool alone cannot rule out a missed even integer.
https://github.com/OurGoldbachProofs/unfinished_files_for_sharing/blob/4144ee057f3b0a939b2477839b8b4a8eff741ae8/lXiaoSel1/Goldbach/fixed-even/C-oai-0a7d702b/v3/tasks/%E5%B7%A5%E5%85%B7%E6%8B%86%E9%A2%98-%E7%AC%AC%E4%BA%8C%E6%89%B9.zh.md#L58-L66
https://github.com/OurGoldbachProofs/unfinished_files_for_sharing/blob/4144ee057f3b0a939b2477839b8b4a8eff741ae8/lXiaoSel1/Goldbach/fixed-even/C-oai-0a7d702b/v3/release97/closing/public-163.zh.md#L32
https://github.com/CGandGameEngineLearner/goldbach-proofs/blob/07b13218253a3a5c4bf5aaea777d582bbf89ee9d/lean/Conjectures/Goldbach/FixedEvenMovingWeightedExceptionalMeasure.lean#L105-L183
https://github.com/OurGoldbachProofs/unfinished_files_for_sharing/commit/4144ee057f3b0a939b2477839b8b4a8eff741ae8

   ```lean
   by
     classical
     exact ∀ (n : ℕ) (T H C D : ℝ) (μ : Fin n → ℝ)
       (a b : Fin n → ℝ → ℝ) (A : Fin n → ℝ → ℝ → ℂ)
       (M : ℝ → ℝ → ℂ) (G : ℝ → ℂ),
       0 ≤ T → 0 ≤ H → 0 ≤ C → 0 ≤ D → (∀ i, 0 ≤ μ i) →
       let I := Set.Icc (-T) T
       (∀ i, MeasureTheory.IntegrableOn (a i) I ∧ MeasureTheory.IntegrableOn (b i) I ∧
         (∫ x in I, |a i x|) ≤ H ∧ (∫ x in I, |b i x|) ≤ H ∧
         Measurable (Function.uncurry (A i)) ∧
         ∀ x ∈ I, ∀ y ∈ I, ‖A i x y‖ ≤ |a i x| * |b i y|) →
       Measurable (Function.uncurry M) → (∀ x ∈ I, ∀ y ∈ I, ‖M x y‖ ≤ C) →
       MeasureTheory.Integrable G → (∫ u, ‖G u‖) ≤ D → (∀ u, 2*T < |u| → G u = 0) →
       let sec := fun (f : ℝ → ℝ → ℂ) (u : ℝ) =>
         ∫ x in {x : ℝ | x ∈ I ∧ u-x ∈ I}, f x (u-x)
       let f := fun u : ℝ => (∑ i, (μ i : ℂ) * sec (A i) u) - sec M u + G u
       let Z := fun u : ℝ => (1+u^2)*‖f u‖
       let E := {u : ℝ | 1 < Z u}
       let m := (MeasureTheory.volume E).toReal
       let K := (1+4*T^2)*((∑ i, μ i)*H^2 + 4*T^2*C + D)
       MeasureTheory.Integrable Z ∧ (∫ u, Z u) ≤ K ∧
       MeasureTheory.volume E < ⊤ ∧
       MeasureTheory.Integrable (fun u => max 0 (Real.log (Z u))) ∧
       (∫ u, max 0 (Real.log (Z u))) ≤ m*Real.log (max 1 K) + Real.exp (-1)
   ```
