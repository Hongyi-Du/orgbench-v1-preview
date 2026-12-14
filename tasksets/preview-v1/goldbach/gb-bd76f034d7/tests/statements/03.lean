letI := Classical.propDecidable;
(∀ (Z U0 : ℕ),
  1 ≤ Z → 1 ≤ U0 →
  let R_Z : ℕ → ℤ := fun n =>
    if 1 ≤ n ∧ (∀ p ∈ n.primeFactors, Z < p) then 1 else 0
  let F : ℕ → ℤ := fun n => ArithmeticFunction.moebius n * R_Z n
  let M : ℕ → ℤ := fun n => if n ≤ U0 then F n else 0
  let mu0 : ℕ → ℤ := fun n => if n ≤ U0 then ArithmeticFunction.moebius n else 0
  let e0 : ℕ → ℤ := fun n =>
    (if n = 1 then (1 : ℤ) else 0) - (Nat.divisors n).sum mu0
  let dconv : (ℕ → ℤ) → (ℕ → ℤ) → (ℕ → ℤ) := fun A B n =>
    (Nat.divisors n).sum (fun d => A d * B (n / d))
  ∀ n : ℕ, 1 ≤ n →
    dconv F R_Z n = (if n = 1 then 1 else 0) ∧
    F n = 2 * M n - dconv (dconv M M) R_Z n +
      dconv (fun k => (ArithmeticFunction.moebius k - mu0 k) * R_Z k)
        (fun k => e0 k * R_Z k) n) ∧
(let d4 : ℕ → ℕ := fun y =>
  ((Finset.univ : Finset (Fin 4 → Finset.Icc 1 y)).filter
    (fun f => Finset.prod Finset.univ (fun i : Fin 4 => ((f i : Finset.Icc 1 y) : ℕ)) = y)).card
 ∀ (nu N : ℕ) (Y0 : ℝ),
  1 ≤ nu → 1 ≤ N → 1 ≤ Y0 →
  (((Finset.Icc (1 : ℕ) N).filter
    (fun y0 : ℕ => (∀ p ∈ y0.primeFactors, p ∣ nu) ∧ Y0 < (y0 : ℝ))).sum
      (fun y0 : ℕ => (d4 y0 : ℝ) / (y0 : ℝ))) ≤
    Y0 ^ (- (1 / 2 : ℝ)) * ((256 : ℝ) ^ nu.primeFactors.card))