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