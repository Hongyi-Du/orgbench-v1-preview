letI := Classical.propDecidable;
∀ U V n : ℕ, 1 ≤ U → 1 ≤ V → U < n →
  ArithmeticFunction.vonMangoldt n =
    (Finset.sum ((Nat.divisors n).filter (fun d : ℕ => d ≤ V)) (fun d : ℕ =>
      ((ArithmeticFunction.moebius d : ℤ) : ℝ) * Real.log ((n / d : ℕ) : ℝ))) -
    (Finset.sum ((Nat.divisors n).filter (fun d : ℕ => d ≤ V)) (fun d : ℕ =>
      ((ArithmeticFunction.moebius d : ℤ) : ℝ) *
        Finset.sum ((Nat.divisors (n / d)).filter (fun m : ℕ => m ≤ U))
          (fun m : ℕ => ArithmeticFunction.vonMangoldt m))) +
    (Finset.sum ((Nat.divisors n).filter (fun m : ℕ => U < m)) (fun m : ℕ =>
      ArithmeticFunction.vonMangoldt m *
        Finset.sum ((Nat.divisors (n / m)).filter (fun d : ℕ => V < d))
          (fun d : ℕ => ((ArithmeticFunction.moebius d : ℤ) : ℝ))))