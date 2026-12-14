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