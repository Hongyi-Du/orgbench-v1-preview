letI := Classical.propDecidable;
∃ C : ℝ, 0 < C ∧
  ∀ q : ℕ, 2 ≤ q →
    ∀ χ : ℕ → ℂ,
      χ 1 = 1 →
      (∀ m n : ℕ, χ (m * n) = χ m * χ n) →
      (∀ n : ℕ, χ (n + q) = χ n) →
      (∀ n : ℕ, Nat.Coprime n q → ‖χ n‖ = 1) →
      (∀ n : ℕ, ¬Nat.Coprime n q → χ n = 0) →
      Finset.sum (Finset.Icc 1 q) χ = 0 →
      ∀ M N : ℕ,
        ‖Finset.sum (Finset.Icc (M + 1) (M + N)) χ‖ ≤
          C * Real.sqrt (q : ℝ) * Real.log (q : ℝ)