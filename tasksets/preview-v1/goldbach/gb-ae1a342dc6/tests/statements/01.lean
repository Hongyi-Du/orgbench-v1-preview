by
  classical
  exact ∀ (X : ℝ) (H : ℕ) (F : ℕ → ℝ),
    10 ≤ H → (H : ℝ) ≤ X → (∀ n : ℕ, 0 ≤ F n ∧ F n ≤ 1) →
    let A : ℕ → ℝ := fun n => (1 / (H : ℝ)) *
      Finset.sum (Finset.Icc 1 H) (fun i => F (n + i))
    let D : ℝ := (1 / X) * Finset.sum (Finset.Icc ⌈X⌉₊ ⌊2 * X⌋₊) F
    let C : ℝ → ℝ := fun z => (1 / (H : ℝ)) *
      Finset.sum (Finset.Icc (max 1 ⌈z⌉₊) ⌊z + (H : ℝ)⌋₊) F
    (∀ᵐ z ∂(MeasureTheory.volume.restrict (Set.Icc X (2 * X))), C z = A ⌊z⌋₊) ∧
    |(1 / X) * intervalIntegral (fun z : ℝ => A ⌊z⌋₊)
        X (2 * X) MeasureTheory.volume - D| ≤ ((H : ℝ) + 5) / (2 * X) ∧
    (∀ d : ℝ, 0 ≤ d → d ≤ 1 →
      |(1 / X) * intervalIntegral (fun z : ℝ => (A ⌊z⌋₊ - d) ^ 2)
          X (2 * X) MeasureTheory.volume -
        (1 / X) * Finset.sum (Finset.Icc ⌈X⌉₊ ⌊2 * X⌋₊)
          (fun n => (A n - d) ^ 2)| ≤ 2 / X)