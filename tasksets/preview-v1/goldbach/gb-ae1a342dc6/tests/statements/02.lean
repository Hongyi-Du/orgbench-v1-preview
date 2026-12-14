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