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