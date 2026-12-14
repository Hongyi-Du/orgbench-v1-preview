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