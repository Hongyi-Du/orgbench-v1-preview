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