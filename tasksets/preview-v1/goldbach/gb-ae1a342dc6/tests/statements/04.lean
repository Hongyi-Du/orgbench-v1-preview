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