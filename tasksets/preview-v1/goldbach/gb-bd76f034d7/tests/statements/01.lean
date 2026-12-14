letI := Classical.propDecidable;
(∃ C_min : ℝ, 0 < C_min ∧
  ∀ (x α : ℝ) (a : ℤ) (q : ℕ),
    3 ≤ x → 1 ≤ q → Nat.Coprime (Int.natAbs a) q →
    |α - ((a : ℝ) / (q : ℝ))| ≤ 1 / ((q : ℝ) ^ 2) →
    ‖∑ n ∈ Finset.Icc 1 ⌊x⌋₊,
      ((ArithmeticFunction.vonMangoldt n : ℝ) : ℂ) *
        Complex.exp (2 * (Real.pi : ℂ) * Complex.I * (((α * (n : ℝ)) : ℝ) : ℂ))‖ ≤
      C_min * ((Real.log x) ^ 4) *
        (x * ((q : ℝ) ^ (-((1 : ℝ) / 2))) +
         (x ^ ((4 : ℝ) / 5)) +
         (x ^ ((1 : ℝ) / 2)) * ((q : ℝ) ^ ((1 : ℝ) / 2)))) ∧
(∀ B : ℝ, 0 < B →
  ∃ C_arc : ℝ, 0 < C_arc ∧
    ∀ (N : ℕ) (α : ℝ) (a : ℤ) (q : ℕ),
      4 ≤ N → 1 ≤ q → Nat.Coprime (Int.natAbs a) q →
      ((Real.log (N : ℝ)) ^ (2 * B + 10)) ≤ (q : ℝ) →
      (q : ℝ) ≤ (N : ℝ) / ((Real.log (N : ℝ)) ^ (2 * B + 10)) →
      |α - ((a : ℝ) / (q : ℝ))| ≤ 1 / ((q : ℝ) ^ 2) →
      ‖∑ n ∈ Finset.Icc 1 N,
        ((ArithmeticFunction.vonMangoldt n : ℝ) : ℂ) *
          Complex.exp (2 * (Real.pi : ℂ) * Complex.I * (((α * (n : ℝ)) : ℝ) : ℂ))‖ ≤
        C_arc * (N : ℝ) / ((Real.log (N : ℝ)) ^ B))