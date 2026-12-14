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