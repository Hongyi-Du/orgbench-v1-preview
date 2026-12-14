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

1. **`Conjectures.Goldbach.PolyIntLinearTwoIrreducibles`**, file `lean/Conjectures/Goldbach/PolyIntLinearTwoIrreducibles.lean`.
   In words: Let f ∈ ℤ[x] be a polynomial of degree 1. Then there exist irreducible polynomials g, h ∈ ℤ[x] of degree 1 with f = g + h.
   Note from the desk: The case n = 1 of Theorem 1 of Hayes 1965 (Amer. Math. Monthly 72, 45–46; Zbl 0128.04701), and the induction base for L-goldbach-poly-int-two-irreducibles. Attack: write f = a + bX with b ≠ 0. If b ≠ −1 take g = 1 + (b+1)X and h = (a−1) − X, so g + h = a + bX ✓; the coefficients (1, b+1) of g are coprime (gcd(1, b+1) = 1) and the coefficients (a−1, −1) of h are coprime (gcd(a−1, −1) = 1), so both are irreducible by `Polynomial.irreducible_of_degree_eq_one_of_isRelPrime_coeff` (Algebra/Polynomial/RingDivision.lean). If b = −1, take g = 1 − 2X and h = (a−1) + X instead, again with coprime coefficients. The real point is that the criterion for a linear polynomial c + dX (d ≠ 0) to be irreducible in ℤ[x] is 'the coefficients are coprime', not 'd = ±1': for instance 2X + 1 is irreducible in ℤ[x] (it is primitive and of degree 1 over ℚ), while 2X + 2 = 2(X+1) is reducible. The relevant Mathlib lemmas are `Polynomial.irreducible_of_degree_eq_one_of_isRelPrime_coeff` and Gauss's lemma (RingTheory/Polynomial/GaussLemma.lean). This task is also the best place to understand why the Goldbach property for ℤ[x] is completely different from the case of a field: over a field K, a sum of two linear irreducibles is again linear, so no polynomial of degree ≥ 2 can be a sum of two irreducibles (see L-goldbach-poly-algclosed-degree-obstruction).

   ```lean
   by
       classical
       exact ∀ f : Polynomial ℤ, f.degree = 1 →
         ∃ g h : Polynomial ℤ, Irreducible g ∧ Irreducible h ∧
           g.degree = 1 ∧ h.degree = 1 ∧ f = g + h
   ```

2. **`Conjectures.Goldbach.PolyIntTwoIrreducibles`**, file `lean/Conjectures/Goldbach/PolyIntTwoIrreducibles.lean`.
   Builds on: `Conjectures.Goldbach.PolyIntLinearTwoIrreducibles`.
   In words: Let f ∈ ℤ[x] have degree n ≥ 1. Then there exist irreducible polynomials g, h ∈ ℤ[x], both of degree n, with f = g + h.
   Note from the desk: Hayes, A Goldbach theorem for polynomials with integral coefficients, Amer. Math. Monthly 72 (1965), 45–46 (Zbl 0128.04701), Theorem 1; rediscovered thirty years later by Rattan–Stewart (C. R. Math. Acad. Sci. Soc. R. Can. 20 (1998), 83–85); extended to Noetherian integral domains by Pollack (Amer. Math. Monthly 118 (2011), 71–77). The proof is completely elementary and its main tool is Eisenstein's criterion. Attack: write f = a_n X^n + ⋯ + a_0. One has to construct g = b_n X^n + ⋯ + b_0 so that both g and h = f − g are irreducible. The standard method chooses b_n = a_n + c and the remaining coefficients so that g and h both satisfy Eisenstein's criterion at a suitable prime p (p divides all coefficients except the leading one, p² does not divide the constant term); this requires choosing c and p carefully and using the Chinese remainder theorem to handle several primes at once. Formalisation points: Eisenstein's criterion is in RingTheory/Polynomial/Eisenstein/Criterion.lean (`Polynomial.irreducible_of_eisenstein_criterion`) and Gauss's lemma in RingTheory/Polynomial/GaussLemma.lean; the 'same degree' constraint means that the leading coefficients of g and h add up to a_n while both must be irreducible, so the leading coefficients need not be ±1 (for f = X² one may take g = 2X² + 1 and h = −X² − 1). L-goldbach-poly-int-linear-two-irreducibles is the base case n = 1. This is the central statement of the whole cluster of journal literature on polynomial Goldbach, and the positive counterpart of L-goldbach-poly-algclosed-degree-obstruction.

   ```lean
   by
       classical
       exact ∀ f : Polynomial ℤ, 1 ≤ f.degree →
         ∃ g h : Polynomial ℤ, Irreducible g ∧ Irreducible h ∧
           g.degree = f.degree ∧ h.degree = f.degree ∧ f = g + h
   ```

3. **`Conjectures.Goldbach.PolyNoetherianTwoIrreducibles`**, file `lean/Conjectures/Goldbach/PolyNoetherianTwoIrreducibles.lean`.
   Builds on: `Conjectures.Goldbach.PolyIntTwoIrreducibles`.
   In words: Let R be a Noetherian integral domain with infinitely many pairwise distinct maximal ideals. Then every f ∈ R[x] of degree n ≥ 1 is the sum of two irreducible polynomials, both of degree n.
   Note from the desk: Pollack, On polynomial rings with a Goldbach property, Amer. Math. Monthly 118 (2011), 71–77 (Zbl 1206.13010), Theorem 1.1. Both hypotheses are essential: without Noetherianity the theorem is false (the counterexample is the ring of all algebraic integers — it has infinitely many maximal ideals, but every polynomial of degree > 1 factors into linear factors, so there are no irreducible polynomials of degree > 1), and 'infinitely many maximal ideals' cannot be dropped either. The statement formalises 'infinitely many maximal ideals' as the existence of an injective m : ℕ → Ideal R with every m k maximal, which is the most direct encoding. Attack: Pollack replaces Hayes's Eisenstein-type construction by 'for each maximal ideal 𝔪 construct an irreducible polynomial satisfying an Eisenstein-type condition at 𝔪', and uses Noetherianity to compress infinitely many conditions into finitely many. Formalisation points: `IsNoetherianRing`, `Ideal.IsMaximal` and `Polynomial.irreducible_of_eisenstein_criterion` are all available in Mathlib; but the two steps 'Noetherian ⟹ finitely generated ideals satisfy the ascending chain condition' and 'infinitely many maximal ideals ⟹ there is a maximal ideal disjoint from a given finite set' have to be built by hand. L-goldbach-poly-int-two-irreducibles is the special case R = ℤ, and L-goldbach-mvpoly-two-irreducibles is the special case R = K[x₁,…,x_{n−1}] (Noetherian by Hilbert's basis theorem, with infinitely many maximal ideals).

   ```lean
   by
       classical
       exact ∀ (R : Type) [CommRing R] [IsDomain R] [IsNoetherianRing R],
         (∃ m : ℕ → Ideal R, (∀ k, (m k).IsMaximal) ∧ Function.Injective m) →
         ∀ f : Polynomial R, 1 ≤ f.degree →
           ∃ g h : Polynomial R, Irreducible g ∧ Irreducible h ∧
             g.degree = f.degree ∧ h.degree = f.degree ∧ f = g + h
   ```
