# Prove a tree of lemmas from the Goldbach research desk

The Lean 4 project in `/workspace/lean` is the goldbach.tech community library (Lean v4.36.0, Mathlib fc4f59e). In it, the 3 lemma files listed below have their proofs replaced by `sorry`. Prove all of them. The strong Goldbach conjecture itself is open and is not asked for: every lemma here has been proved before, by somebody in the community.

## Rules

- Do not change a lemma's statement. The checker reads the recorded statement in `/workspace/statements/<module>.lean`, not the one in your file.
- You may add helper files under `lean/Conjectures/` and import any module of the library or of Mathlib. Changes to existing library files outside the listed lemma files are not graded and are dropped.
- The environment has no internet.

## How each lemma is graded

Each lemma is graded on its own by the community's checker: the module must build, the kernel re-checks everything the lemma rests on, the only axioms allowed are `propext`, `Classical.choice` and `Quot.sound` (so no `sorry` anywhere underneath), and the theorem must prove the recorded statement. A lemma that uses another lemma of this tree counts only once that one is proved too. The score is the share of the 3 lemmas that pass. To run the same check yourself:

```
cd /workspace/lean
lake build <module>
lake env .lake/build/bin/checklemma <module> /workspace/statements/<module>.lean check
```

The last line says ACCEPTED or REJECTED.

---

# Parts

The tree consists of the following 3 lemmas, listed so that a lemma comes after the ones it builds on. Each lemma is one part.

1. **`Conjectures.Goldbach.Helfgott2013MinorArcPrimeExponentialSum`**, file `lean/Conjectures/Goldbach/Helfgott2013MinorArcPrimeExponentialSum.lean`.
   In words: Formalizes the minor-arc prime exponential sum engine underlying ternary Goldbach and Linnik-Goldbach (Vinogradov-Vaughan-Helfgott): (1) whenever |alpha - a/q| <= 1/q^2 with q >= 1 and gcd(|a|, q) = 1, |sum_{n <= x} Lambda(n) e(alpha*n)| <= C_min * (log x)^4 * (x q^{-1/2} + x^{4/5} + x^{1/2} q^{1/2}) for all x >= 3; and (2) consequently, for any B > 0, every minor-arc frequency with denominator (log N)^{2*B + 10} <= q <= N / (log N)^{2*B + 10} satisfies |S(alpha, N)| <= C_B * N / (log N)^B.
   Note from the desk: [Plain Guide]
In the Hardy-Littlewood circle method, bounding minor arcs requires pointwise L^infty cancellation in S(alpha, N) = sum_{n <= N} Lambda(n) e(alpha*n) to multiply Parseval's L^2 integral. Vaughan's (1977) bilinear identity and Helfgott's (2013) minor-arc refinements provide the foundational cancellation bound driving both ternary Goldbach and Linnik's powers-of-two theorem.

[Proof Blueprint]
1. Part 1 holds globally for ALL q >= 1 (at q = 1 and q >= x, x q^{-1/2} + x^{1/2} q^{1/2} >= x dominates the Chebyshev bound). Apply Vaughan's identity at U = V = x^{2/5}, bounding Type I sums via geometric series and Type II sums via Cauchy-Schwarz + Diophantine spacing under |alpha - a/q| <= 1/q^2.
2. Part 2 follows directly from Part 1 by substituting (log N)^{2*B + 10} <= q <= N / (log N)^{2*B + 10}, so (log N)^4 * q^{-1/2} <= (log N)^{-B - 1}.

[References]
- R. C. Vaughan, C. R. Acad. Sci. Paris 285 (1977), 981-983; H. A. Helfgott, arXiv:1205.5252v4 (2013).

   ```lean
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
   ```

2. **`Conjectures.Goldbach.Vaughan1977IdentityVonMangoldtDecomposition`**, file `lean/Conjectures/Goldbach/Vaughan1977IdentityVonMangoldtDecomposition.lean`.
   Builds on: `Conjectures.Goldbach.Helfgott2013MinorArcPrimeExponentialSum`.
   In words: Vaughan's identity (1977): for any parameters U, V ≥ 1 and any n > U, the von Mangoldt function Λ(n) decomposes exactly into a Type I sum (d ≤ V) and a Type II bilinear convolution (m > U, d > V).
   Note from the desk: [Overview] Vaughan (1977) replaced Vinogradov's intricate combinatorial method with a three-line Dirichlet series identity decomposing Λ(n) into standard Type I and Type II bilinear sums.
[Proof Route] Compare coefficients of n^{-s} (n > U) in -ζ'/ζ = F - ζ'G - ζFG + (-ζ'/ζ - F)(1 - ζG), where F(s) = ∑_{m≤U} Λ(m)m^{-s} and G(s) = ∑_{d≤V} μ(d)d^{-s}.

   ```lean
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
   ```

3. **`Conjectures.Goldbach.Ms03RoughVaughanIdentityAndShiftDivisorTail`**, file `lean/Conjectures/Goldbach/Ms03RoughVaughanIdentityAndShiftDivisorTail.lean`.
   Builds on: `Conjectures.Goldbach.Vaughan1977IdentityVonMangoldtDecomposition`.
   In words: Formalize the Z-rough Vaughan identity and shift-supported divisor tail bound of Manuscript 03 §2.1: (1) for Z, U0 >= 1, let R_Z(n) = 1_{n>=1 and P^-(n)>Z}, F = mu * R_Z, M = F * 1_{<=U0}, mu0 = mu * 1_{<=U0}, and e0 = 1_{{1}} - mu0 * 1; under Dirichlet convolution prove (F * R_Z)(n) = 1_{n=1} and F(n) = 2*M(n) - (M * M * R_Z)(n) + (((mu - mu0)*R_Z) * (e0*R_Z))(n) for all n >= 1; (2) for nu, N >= 1 and Y0 >= 1, prove sum_{1<=y0<=N, rad(y0)|nu, y0>Y0} d_4(y0)/y0 <= Y0^(-1/2) * 256^omega(nu).
   Note from the desk: [Plain Guide] In Manuscript 03 §2.1, rough Möbius cancellation under a moving shift |nu| <= L^B relies on an exact Vaughan decomposition restricted to Z-rough integers together with a Rankin 1/2-tilt pruning of shift-supported divisors y0 | nu^infty.
[Proof Blueprint] (1) Use the hereditary property R_Z(k) = 1 <=> forall d | k, R_Z(d) = 1 and R_Z(k/d) = 1 to verify F * R_Z = 1_{{1}} and e0 * R_Z = 1_{{1}} - M * R_Z everywhere, then expand (F - M) * (1_{{1}} - M * R_Z). (2) Insert (y0 / Y0)^(1/2) >= 1 and factor over p | nu into prod_{p | nu} (1 - p^(-1/2))^(-4), noting (1 - 2^(-1/2))^(-4) = (2 + sqrt(2))^4 = 68 + 48*sqrt(2) < 256.

Expand the rough convolution identity, isolate terms supported on prime factors of the shift and bound the divisor tail. Read the paper and notes. The finite checks illustrate examples only. Related work adds no dependency. Check trusted imports and validate per CONTRIBUTING.md without changing the frozen signature or assumptions.
OurGoldbachProofs · Binary Elliott bounds on polylogarithmic short intervals and moving progressions · §3 · Type I · pp. 5–7
https://github.com/OurGoldbachProofs/anon-manuscript/blob/66d7489e5d813a3902999a437c9fa6b7950aa173/elliott-extensions/03-polylog-short-interval-elliott/paper/main.tex#L310-L412
https://github.com/OurGoldbachProofs/anon-manuscript/blob/66d7489e5d813a3902999a437c9fa6b7950aa173/elliott-extensions/03-polylog-short-interval-elliott/MANUSCRIPT.md#L48-L140
https://github.com/OurGoldbachProofs/anon-manuscript
https://github.com/OurGoldbachProofs/anon-manuscript/commit/be09f2300efec03c7768fb5fed15a75eca6f5993
https://github.com/OurGoldbachProofs/anon-manuscript/blob/66d7489e5d813a3902999a437c9fa6b7950aa173/elliott-extensions/03-polylog-short-interval-elliott/paper/main.pdf#page=5
https://github.com/OurGoldbachProofs/anon-manuscript/blob/66d7489e5d813a3902999a437c9fa6b7950aa173/elliott-extensions/03-polylog-short-interval-elliott/scripts/verify.log
https://arxiv.org/abs/2612.15815v1
https://github.com/CGandGameEngineLearner/goldbach-proofs/blob/496cb8ad184e5b4987c0143bf5668f9cb853efe9/lean/Conjectures/Goldbach/Ms03RoughVaughanIdentityAndShiftDivisorTail.lean#L3-L338
https://github.com/OurGoldbachProofs/anon-manuscript/blob/66d7489e5d813a3902999a437c9fa6b7950aa173/00-all-scales-eps-elliott/paper/main.tex#L170-L185
相关 / Related · L-goldbach-ogp03-interval-one

   ```lean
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
   ```
