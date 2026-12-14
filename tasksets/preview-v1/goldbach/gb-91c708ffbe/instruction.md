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

1. **`Conjectures.Goldbach.PolyaVinogradov1918CharacterSumBound`**, file `lean/Conjectures/Goldbach/PolyaVinogradov1918CharacterSumBound.lean`.
   In words: George Pólya (1918) and I. M. Vinogradov (1918) independently proved the classical uniform character-sum bound: there exists an absolute constant C > 0 such that for every modulus q ≥ 2, every non-principal Dirichlet character χ mod q, and all integers M, N ≥ 1, ‖∑_{n=M+1}^{M+N} χ(n)‖ ≤ C * sqrt(q) * log q.
   Note from the desk: Via discrete Fourier expansion and the Gauss sum bound |τ(χ)| = √q, Pólya–Vinogradov gives the length-independent bound O(√q log q), launching the entire theory of character sums.

   ```lean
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
   ```

2. **`Conjectures.Goldbach.Gauss1811PrimitiveGaussSumModulusSqrtQ`**, file `lean/Conjectures/Goldbach/Gauss1811PrimitiveGaussSumModulusSqrtQ.lean`.
   Builds on: `Conjectures.Goldbach.PolyaVinogradov1918CharacterSumBound`.
   In words: Gauss sum modulus theorem for primitive characters (1811): for every primitive Dirichlet character χ modulo q ≥ 2, the Gauss sum τ(χ) = ∑_{a=1}^q χ(a) e(a/q) satisfies |τ(χ)| = √q.
   Note from the desk: [Overview] Gauss sums bridge multiplicative characters and additive exponentials; the exact identity |τ(χ)| = √q for primitive characters underpins L-function functional equations and Pólya–Vinogradov.
[Proof Route] Establish separability τ(n, χ) = conj(χ(n)) τ(χ) from primitivity, then sum |τ(n, χ)|² over n mod q in two ways to get |τ(χ)|² φ(q) = q φ(q).

   ```lean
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
   ```

3. **`Conjectures.Goldbach.Ms04GaussianUnitCompatibilityAndModpConic`**, file `lean/Conjectures/Goldbach/Ms04GaussianUnitCompatibilityAndModpConic.lean`.
   Builds on: `Conjectures.Goldbach.Gauss1811PrimitiveGaussSumModulusSqrtQ`.
   In words: Formalize Gaussian unit-associate compatibility and the mod-p shifted quadratic conic count of Manuscript 04 §4.2 & §5: (1) for any zeta in C with zeta^4 = 1 and integer k : Z, setting w = zeta * i^k satisfies w^4 = 1 and sum_{j=0}^3 w^j = (if w = 1 then 4 else 0); (2) for every odd prime p >= 3, #{(u, v) in (ZMod p)^2 : v^2 = u*(u + 1)} = p - 1, and whenever p % 8 = 1 there exists zeta in ZMod p with zeta^2 = -1 and IsSquare(zeta).
   Note from the desk: [Plain Guide] Captures two key algebraic mechanisms in Z[i] (Manuscript 04 §4.2 & §5): (1) summing over the 4 unit associates projects multiplicative-angular characters onto the compatibility condition chi(i)*i^k = 1; (2) above primes p = 1 (mod 8), the fourth root of unity is a quadratic residue so the split-prime quadratic character is unit-compatible while the conic v^2 = u(u+1) has p - 1 points (character sum -1), ruling out fixed conductor cutoffs.
[Proof Blueprint] (1) Verify w^4 = zeta^4 * (i^4)^k = 1 and factor w^4 - 1 = (w - 1)*(1 + w + w^2 + w^3). (2) For odd prime p, invert 2 in ZMod p to rewrite v^2 = u*(u+1) as (2u + 1 - 2v)*(2u + 1 + 2v) = 1, bijecting solutions onto x = 2u + 1 - 2v in (ZMod p)^x of size p - 1; for 8 | (p - 1), take an element eta of order 8 in the cyclic group (ZMod p)^x and set zeta = eta^2.

Sum over four units to test compatibility. Separate degenerate and regular fibers of the finite-field conic. Read the paper and notes. The finite checks illustrate examples only. Related work adds no dependency. Check trusted imports and validate per CONTRIBUTING.md without changing the frozen signature or assumptions.
OurGoldbachProofs · Two-point Kubilius laws in number fields and short exponential sums over the Gaussian integers · §§5–6 · Units · pp. 9–12
https://github.com/OurGoldbachProofs/anon-manuscript/blob/66d7489e5d813a3902999a437c9fa6b7950aa173/elliott-extensions/04-numberfield-kubilius-and-2d-mrt/paper/main.tex#L580-L605
https://github.com/OurGoldbachProofs/anon-manuscript/blob/66d7489e5d813a3902999a437c9fa6b7950aa173/elliott-extensions/04-numberfield-kubilius-and-2d-mrt/paper/main.tex#L810-L847
https://github.com/OurGoldbachProofs/anon-manuscript/blob/66d7489e5d813a3902999a437c9fa6b7950aa173/elliott-extensions/04-numberfield-kubilius-and-2d-mrt/MANUSCRIPT.md#L156-L211
https://github.com/OurGoldbachProofs/anon-manuscript/blob/66d7489e5d813a3902999a437c9fa6b7950aa173/elliott-extensions/04-numberfield-kubilius-and-2d-mrt/MANUSCRIPT.md#L272-L291
https://github.com/OurGoldbachProofs/anon-manuscript
https://github.com/OurGoldbachProofs/anon-manuscript/commit/be09f2300efec03c7768fb5fed15a75eca6f5993
https://github.com/OurGoldbachProofs/anon-manuscript/blob/66d7489e5d813a3902999a437c9fa6b7950aa173/elliott-extensions/04-numberfield-kubilius-and-2d-mrt/paper/main.pdf#page=9
https://github.com/OurGoldbachProofs/anon-manuscript/blob/66d7489e5d813a3902999a437c9fa6b7950aa173/elliott-extensions/04-numberfield-kubilius-and-2d-mrt/scripts/verify.log
https://doi.org/10.1112/S0025579300013000
https://github.com/CGandGameEngineLearner/goldbach-proofs/blob/cc32a180e1a15462c8c451db2add245708bec025/lean/Conjectures/Goldbach/Ms04GaussianUnitCompatibilityAndModpConic.lean#L129-L168
相关 / Related · L-goldbach-ogp04-kubilius

   ```lean
   letI := Classical.propDecidable;
   (∀ (zeta : ℂ) (k : ℤ),
     zeta ^ (4 : ℕ) = 1 →
     let w : ℂ := zeta * (Complex.I ^ k)
     w ^ (4 : ℕ) = 1 ∧
     (Finset.range 4).sum (fun j => w ^ j) = (if w = 1 then 4 else 0)) ∧
   (∀ (p : ℕ) [NeZero p],
     p.Prime → 3 ≤ p →
     (((Finset.univ : Finset (ZMod p × ZMod p)).filter
       (fun uv => uv.2 ^ 2 = uv.1 * (uv.1 + 1))).card = p - 1) ∧
     (p % 8 = 1 → ∃ zeta : ZMod p, zeta ^ 2 = -1 ∧ IsSquare zeta))
   ```
