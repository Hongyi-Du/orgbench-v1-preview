letI := Classical.propDecidable;
∀ q : ℕ, 2 ≤ q →
  ∀ χ : ℕ → ℂ,
    χ 1 = 1 →
    (∀ m n : ℕ, χ (m * n) = χ m * χ n) →
    (∀ n : ℕ, χ (n + q) = χ n) →
    (∀ n : ℕ, Nat.Coprime n q → ‖χ n‖ = 1) →
    (∀ n : ℕ, ¬Nat.Coprime n q → χ n = 0) →
    (∀ d : ℕ, 1 ≤ d → d ∣ q → d < q →
      ∃ a : ℕ, Nat.Coprime a q ∧ a % d = 1 % d ∧ χ a ≠ 1) →
    ‖Finset.sum (Finset.Icc 1 q) (fun a : ℕ =>
      χ a * Complex.exp (2 * Real.pi * Complex.I * ((a : ℝ) / (q : ℝ))))‖ =
      Real.sqrt (q : ℝ)