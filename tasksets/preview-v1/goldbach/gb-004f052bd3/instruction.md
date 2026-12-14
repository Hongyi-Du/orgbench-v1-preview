# Prove a tree of lemmas from the Goldbach research desk

The Lean 4 project in `/workspace/lean` is the goldbach.tech community library (Lean v4.36.0, Mathlib fc4f59e). In it, the 5 lemma files listed below have their proofs replaced by `sorry`. Prove all of them. The strong Goldbach conjecture itself is open and is not asked for: every lemma here has been proved before, by somebody in the community.

## Rules

- Do not change a lemma's statement. The checker reads the recorded statement in `/workspace/statements/<module>.lean`, not the one in your file.
- You may add helper files under `lean/Conjectures/` and import any module of the library or of Mathlib. Changes to existing library files outside the listed lemma files are not graded and are dropped.
- The environment has no internet.

## How each lemma is graded

Each lemma is graded on its own by the community's checker: the module must build, the kernel re-checks everything the lemma rests on, the only axioms allowed are `propext`, `Classical.choice` and `Quot.sound` (so no `sorry` anywhere underneath), and the theorem must prove the recorded statement. A lemma that uses another lemma of this tree counts only once that one is proved too. The score is the share of the 5 lemmas that pass. To run the same check yourself:

```
cd /workspace/lean
lake build <module>
lake env .lake/build/bin/checklemma <module> /workspace/statements/<module>.lean check
```

The last line says ACCEPTED or REJECTED.

---

# Parts

The tree consists of the following 5 lemmas, listed so that a lemma comes after the ones it builds on. Each lemma is one part.

1. **`Conjectures.Goldbach.Vdp2L2BilinearMaster`**, file `lean/Conjectures/Goldbach/Vdp2L2BilinearMaster.lean`.
   In words: V2 Upgrade 1: L²×L² Bilinear Master Digit-by-Digit Pairing Inequality (removes L∞ bounds on fIn/fOut, unlocking unbounded weights and dense half-digit subsets)
   Note from the desk: Upgrade the Master Digit-by-Digit Pairing Inequality (Eq. 8) from L∞-bounded fIn, fOut to the exact weighted L²(P)×L²(Q) bilinear operator-norm bound (∏ ρ_i) * ‖fIn‖_{L²(P)} * ‖fOut‖_{L²(Q)} via the same backward-peeling induction.

Check the PDF, TeX, interface and accepted Lean proof below. No Chinese MANUSCRIPT.md in this revision. Check the trusted index before reuse and retain the frozen signature.
Anon., Arbitrary-Base Vilenkin–Dirichlet Cross-Basis Coherence and the Digit-by-Digit Pairing Lemma · §6.1 · pp. 8–9
https://github.com/OurGoldbachProofs/vilenkin-dirichlet-pairing
https://github.com/OurGoldbachProofs/vilenkin-dirichlet-pairing/blob/6e4fe98b9aa2cf801892dabc37010104bec0a5da/paper/main.pdf#page=8
https://github.com/OurGoldbachProofs/vilenkin-dirichlet-pairing/blob/6e4fe98b9aa2cf801892dabc37010104bec0a5da/paper/main.tex#L340-L352
https://github.com/OurGoldbachProofs/vilenkin-dirichlet-pairing/blob/6e4fe98b9aa2cf801892dabc37010104bec0a5da/paper/main.tex#L471-L503
https://github.com/OurGoldbachProofs/vilenkin-dirichlet-pairing/commit/163befdf149fcec14897247a0b00aa45abec2bb6
https://github.com/OurGoldbachProofs/vilenkin-dirichlet-pairing/blob/6e4fe98b9aa2cf801892dabc37010104bec0a5da/lean/VilenkinDirichletPairing/Upgrades.lean#L57-L80
https://github.com/CGandGameEngineLearner/goldbach-proofs/blob/59e04a49ab4a0696074304ac70ec4b500a422c11/lean/Conjectures/Goldbach/Vdp2L2BilinearMaster.lean#L109-L173

   ```lean
   ∀ (b m : ℕ) (hb : 2 ≤ b) (P Q : Fin m → Fin b → ℝ) (ρ : Fin m → ℝ) (v : ℤ), (∀ i d, 0 ≤ P i d) → (∀ i z, 0 ≤ Q i z) → (∀ i, (∑ d : Fin b, P i d) = 1) → (∀ i, (∑ z : Fin b, Q i z) = 1) → (∀ i, 0 ≤ ρ i) → (∀ (i : Fin m) (x : Fin b → ℂ), (∑ z : Fin b, ‖∑ d : Fin b, ((Real.sqrt (P i d * Q i z) : ℝ) : ℂ) * Complex.exp (2 * (Real.pi : ℂ) * Complex.I * (((v * (d.1 : ℤ) * (z.1 : ℤ) : ℤ) : ℂ) / (b : ℂ))) * x d‖ ^ 2) ≤ (ρ i) ^ 2 * ∑ d : Fin b, ‖x d‖ ^ 2) → ∀ (φ : ∀ i : Fin m, (Fin i.1 → Fin b) → Fin b → ℂ) (fIn fOut : (Fin m → Fin b) → ℂ), (∀ i pre z, ‖φ i pre z‖ ≤ 1) → ‖∑ a : Fin m → Fin b, ∑ y : Fin m → Fin b, (((∏ i : Fin m, P i (a i) * Q i (y i)) : ℝ) : ℂ) * fIn a * fOut y * ∏ i : Fin m, (φ i (fun t => a ⟨t.1, Nat.lt_trans t.2 i.2⟩) (y i) * Complex.exp (2 * (Real.pi : ℂ) * Complex.I * (((v * ((a i).1 : ℤ) * ((y i).1 : ℤ) : ℤ) : ℂ) / (b : ℂ))))‖ ≤ (∏ i : Fin m, ρ i) * Real.sqrt (∑ a : Fin m → Fin b, (∏ i : Fin m, P i (a i)) * ‖fIn a‖ ^ 2) * Real.sqrt (∑ y : Fin m → Fin b, (∏ i : Fin m, Q i (y i)) * ‖fOut y‖ ^ 2)
   ```

2. **`Conjectures.Goldbach.VdpPairingStepContraction`**, file `lean/Conjectures/Goldbach/VdpPairingStepContraction.lean`.
   In words: Explicit strict ℓ²→ℓ² operator-norm contraction for the single-step b×b digit-pairing matrix via Frobenius 2×2 minor deficit
   Note from the desk: For M_{z,d} = √(P(d)Q(z)) e(vdz/b) with probability weights P, Q on Fin b, prove (1) ‖Mx‖₂² ≤ ‖x‖₂², and (2) ‖Mx‖₂² ≤ (1 - Δ)‖x‖₂² for Δ = P(d1)P(d2)Q(z1)Q(z2)|1 - e(v(d1-d2)(z1-z2)/b)|². Hint: elementary 5-line identity ‖M‖_F⁴ - ‖M*M‖_F² = (1/2) ∑ |det 2×2|² ≥ 2Δ plus Cauchy–Schwarz (no SVD needed!).

Check the PDF, TeX, interface and accepted Lean proof below. No Chinese MANUSCRIPT.md in this revision. Check the trusted index before reuse and retain the frozen signature.
Anon., Arbitrary-Base Vilenkin–Dirichlet Cross-Basis Coherence and the Digit-by-Digit Pairing Lemma · §4.2 · pp. 6
https://github.com/OurGoldbachProofs/vilenkin-dirichlet-pairing
https://github.com/OurGoldbachProofs/vilenkin-dirichlet-pairing/blob/6e4fe98b9aa2cf801892dabc37010104bec0a5da/paper/main.pdf#page=6
https://github.com/OurGoldbachProofs/vilenkin-dirichlet-pairing/blob/6e4fe98b9aa2cf801892dabc37010104bec0a5da/paper/main.tex#L229-L253
https://github.com/OurGoldbachProofs/vilenkin-dirichlet-pairing/blob/6e4fe98b9aa2cf801892dabc37010104bec0a5da/paper/main.tex#L471-L503
https://github.com/OurGoldbachProofs/vilenkin-dirichlet-pairing/commit/f38982d38da1ba69c2cab465aadf767d2ce95775
https://github.com/OurGoldbachProofs/vilenkin-dirichlet-pairing/blob/6e4fe98b9aa2cf801892dabc37010104bec0a5da/lean/VilenkinDirichletPairing/Interfaces.lean#L125-L138
https://github.com/CGandGameEngineLearner/goldbach-proofs/blob/1a71ac272079c087c695999f944c2e166c45a85c/lean/Conjectures/Goldbach/VdpPairingStepContraction.lean#L197-L210

   ```lean
   ∀ (b : ℕ) (hb : 2 ≤ b) (P Q : Fin b → ℝ) (v : ℤ), (∀ d, 0 ≤ P d) → (∀ z, 0 ≤ Q z) → (∑ d : Fin b, P d) = 1 → (∑ z : Fin b, Q z) = 1 → let M : Fin b → Fin b → ℂ := fun z d => ((Real.sqrt (P d * Q z) : ℝ) : ℂ) * Complex.exp (2 * (Real.pi : ℂ) * Complex.I * (((v * (d.1 : ℤ) * (z.1 : ℤ) : ℤ) : ℂ) / (b : ℂ))); (∀ x : Fin b → ℂ, (∑ z : Fin b, ‖∑ d : Fin b, M z d * x d‖ ^ 2) ≤ ∑ d : Fin b, ‖x d‖ ^ 2) ∧ ∀ (d1 d2 z1 z2 : Fin b), let Δ : ℝ := P d1 * P d2 * Q z1 * Q z2 * ‖(1 : ℂ) - Complex.exp (2 * (Real.pi : ℂ) * Complex.I * (((v * ((d1.1 : ℤ) - (d2.1 : ℤ)) * ((z1.1 : ℤ) - (z2.1 : ℤ)) : ℤ) : ℂ) / (b : ℂ)))‖ ^ 2; ∀ x : Fin b → ℂ, (∑ z : Fin b, ‖∑ d : Fin b, M z d * x d‖ ^ 2) ≤ (1 - Δ) * ∑ d : Fin b, ‖x d‖ ^ 2
   ```

3. **`Conjectures.Goldbach.VdpBAdicInverseDigitStep`**, file `lean/Conjectures/Goldbach/VdpBAdicInverseDigitStep.lean`.
   In words: Exact b-adic inverse digit-by-digit mirror factorization of exp(-2πi c A⁻¹ Y / b^n)
   Note from the desk: Using the 1-step Hensel inverse identity (u + b^i d)⁻¹ ≡ u⁻¹ - b^i d u⁻² (mod b^{i+1}) for i ≥ 1, factor the midpoint linearization phase exp(-2πi c (a + h_0)⁻¹ y / b^n) into unit-modulus lower-digit phases φ_i(a_{≤i}, y_{n-2-i}) times exact mirror-digit bilinear phases exp(2πi v a_{i+1} y_{n-2-i} / b) with v = c (a_0 + h_0)⁻² mod b.

Check the PDF, TeX, interface and accepted Lean proof below. No Chinese MANUSCRIPT.md in this revision. Check the trusted index before reuse and retain the frozen signature.
Anon., Arbitrary-Base Vilenkin–Dirichlet Cross-Basis Coherence and the Digit-by-Digit Pairing Lemma · §4.1 · pp. 5–6
https://github.com/OurGoldbachProofs/vilenkin-dirichlet-pairing
https://github.com/OurGoldbachProofs/vilenkin-dirichlet-pairing/blob/6e4fe98b9aa2cf801892dabc37010104bec0a5da/paper/main.pdf#page=5
https://github.com/OurGoldbachProofs/vilenkin-dirichlet-pairing/blob/6e4fe98b9aa2cf801892dabc37010104bec0a5da/paper/main.tex#L206-L227
https://github.com/OurGoldbachProofs/vilenkin-dirichlet-pairing/blob/6e4fe98b9aa2cf801892dabc37010104bec0a5da/paper/main.tex#L471-L503
https://github.com/OurGoldbachProofs/vilenkin-dirichlet-pairing/commit/f38982d38da1ba69c2cab465aadf767d2ce95775
https://github.com/OurGoldbachProofs/vilenkin-dirichlet-pairing/blob/6e4fe98b9aa2cf801892dabc37010104bec0a5da/lean/VilenkinDirichletPairing/Interfaces.lean#L104-L124
https://github.com/CGandGameEngineLearner/goldbach-proofs/blob/5af30145478ca66be62c3bb7db103b6af3af3bb8/lean/Conjectures/Goldbach/VdpBAdicInverseDigitStep.lean#L155-L172

   ```lean
   ∀ (b n : ℕ) (hb : 2 ≤ b) (hn : 2 ≤ n) (c h0 : ℤ) (a0 : ℕ), a0 < b → Nat.Coprime ((a0 : ℤ) + h0).natAbs b → ∀ (v0 : ℤ), (((a0 : ℤ) + h0 : ℤ) : ZMod b) * (v0 : ZMod b) = 1 → ∃ (φ : ∀ i : Fin (n - 1), (Fin (i.1 + 1) → ℕ) → ℕ → ℂ) (φtop : ℕ → ℂ), (∀ i pre z, ‖φ i pre z‖ = 1) ∧ (∀ z, ‖φtop z‖ = 1) ∧ ∀ (a y : Fin n → ℕ), a ⟨0, by omega⟩ = a0 → (∀ i : Fin n, a i < b) → (∀ j : Fin n, y j < b) → let A : ℤ := h0 + ∑ i : Fin n, ((a i : ℤ) * ((b ^ i.1 : ℕ) : ℤ)); let Y : ℤ := ∑ j : Fin n, ((y j : ℤ) * ((b ^ j.1 : ℕ) : ℤ)); ∀ (u0 : ℤ), (A : ZMod (b ^ n)) * (u0 : ZMod (b ^ n)) = 1 → Complex.exp (-2 * (Real.pi : ℂ) * Complex.I * (((c * u0 * Y : ℤ) : ℂ) / ((b ^ n : ℕ) : ℂ))) = φtop (y ⟨n - 1, by omega⟩) * ∏ i : Fin (n - 1), (φ i (fun t => a ⟨t.1, by have := t.2; have := i.2; omega⟩) (y ⟨n - 2 - i.1, by have := i.2; omega⟩) * Complex.exp (2 * (Real.pi : ℂ) * Complex.I * ((((c * v0 * v0 * (a ⟨i.1 + 1, by have := i.2; omega⟩ : ℤ) * (y ⟨n - 2 - i.1, by have := i.2; omega⟩ : ℤ) : ℤ) : ℂ)) / (b : ℂ))))
   ```

4. **`Conjectures.Goldbach.VdpMidpointLinearization`**, file `lean/Conjectures/Goldbach/VdpMidpointLinearization.lean`.
   In words: Arbitrary-base b^k midpoint b-adic linearization of Dirichlet characters on the upper half of digits
   Note from the desk: For b ≥ 2, k ≥ 2, n = k/2, t = k - n (so 2t ≥ k), and any DirichletCharacter ℂ (b^k), prove there exists c : ℤ (with gcd(|c|, b) = 1 when χ is primitive) such that χ(a + b^t y) = χ(a) * exp(2πi c u y / b^n) whenever a * u = 1 in ZMod (b^n). This is the algebraic engine behind arbitrary-base cross-basis coherence and digit-by-digit pairing.

Check the PDF, TeX, interface and accepted Lean proof below. No Chinese MANUSCRIPT.md in this revision. Check the trusted index before reuse and retain the frozen signature.
Anon., Arbitrary-Base Vilenkin–Dirichlet Cross-Basis Coherence and the Digit-by-Digit Pairing Lemma · §3.1 · pp. 3
https://github.com/OurGoldbachProofs/vilenkin-dirichlet-pairing
https://github.com/OurGoldbachProofs/vilenkin-dirichlet-pairing/blob/6e4fe98b9aa2cf801892dabc37010104bec0a5da/paper/main.pdf#page=3
https://github.com/OurGoldbachProofs/vilenkin-dirichlet-pairing/blob/6e4fe98b9aa2cf801892dabc37010104bec0a5da/paper/main.tex#L120-L129
https://github.com/OurGoldbachProofs/vilenkin-dirichlet-pairing/blob/6e4fe98b9aa2cf801892dabc37010104bec0a5da/paper/main.tex#L471-L503
https://github.com/OurGoldbachProofs/vilenkin-dirichlet-pairing/commit/f38982d38da1ba69c2cab465aadf767d2ce95775
https://github.com/OurGoldbachProofs/vilenkin-dirichlet-pairing/blob/6e4fe98b9aa2cf801892dabc37010104bec0a5da/lean/VilenkinDirichletPairing/Interfaces.lean#L23-L37
https://github.com/CGandGameEngineLearner/goldbach-proofs/blob/5b84b352d06e97a06b5dd25c0671e1e38be3ad71/lean/Conjectures/Goldbach/VdpMidpointLinearization.lean#L91-L111

   ```lean
   ∀ (b k : ℕ) (hb : 2 ≤ b) (hk : 2 ≤ k) (χ : DirichletCharacter ℂ (b ^ k)), let n := k / 2; let t := k - n; ∃ c : ℤ, (DirichletCharacter.IsPrimitive χ → Nat.Coprime c.natAbs b) ∧ ∀ (a u y : ℤ), (a : ZMod (b ^ n)) * (u : ZMod (b ^ n)) = 1 → χ ((a + ((b ^ t : ℕ) : ℤ) * y : ℤ) : ZMod (b ^ k)) = χ (a : ZMod (b ^ k)) * Complex.exp (2 * (Real.pi : ℂ) * Complex.I * (((c * u * y : ℤ) : ℂ) / ((b ^ n : ℕ) : ℂ)))
   ```

5. **`Conjectures.Goldbach.Vdp2CompositeConductorWaring`**, file `lean/Conjectures/Goldbach/Vdp2CompositeConductorWaring.lean`.
   Builds on: `Conjectures.Goldbach.VdpMidpointLinearization`, `Conjectures.Goldbach.VdpBAdicInverseDigitStep`, `Conjectures.Goldbach.VdpPairingStepContraction`, `Conjectures.Goldbach.Vdp2L2BilinearMaster`.
   In words: V2 Upgrade 5: All-conductors (d | b^k) power saving and Composite-Base Multiplicative Digital Waring / Equidistribution Theorem in (ℤ/b^kℤ)× with bounded s independent of k
   Note from the desk: Extend digit-pairing to all non-principal characters χ mod b^k of arbitrary composite conductor d | b^k by splitting at the maximum local prime-power height j*, yielding C * cond(χ)^{-η} * |E|. Summing over all b-smooth divisors d | b^k converges for bounded s > 1/η (independent of k), proving uniform multiplicative Waring equidistribution E^s = (ℤ/b^kℤ)× for all k ≥ 1.

Check the PDF, TeX, interface and accepted Lean proof below. No Chinese MANUSCRIPT.md in this revision. Check the trusted index before reuse and retain the frozen signature.
Anon., Arbitrary-Base Vilenkin–Dirichlet Cross-Basis Coherence and the Digit-by-Digit Pairing Lemma · §6.5 · pp. 10–11
https://github.com/OurGoldbachProofs/vilenkin-dirichlet-pairing
https://github.com/OurGoldbachProofs/vilenkin-dirichlet-pairing/blob/6e4fe98b9aa2cf801892dabc37010104bec0a5da/paper/main.pdf#page=10
https://github.com/OurGoldbachProofs/vilenkin-dirichlet-pairing/blob/6e4fe98b9aa2cf801892dabc37010104bec0a5da/paper/main.tex#L420-L447
https://github.com/OurGoldbachProofs/vilenkin-dirichlet-pairing/blob/6e4fe98b9aa2cf801892dabc37010104bec0a5da/paper/main.tex#L471-L503
https://github.com/OurGoldbachProofs/vilenkin-dirichlet-pairing/commit/163befdf149fcec14897247a0b00aa45abec2bb6
https://github.com/OurGoldbachProofs/vilenkin-dirichlet-pairing/blob/6e4fe98b9aa2cf801892dabc37010104bec0a5da/lean/VilenkinDirichletPairing/Upgrades.lean#L167-L188
https://github.com/CGandGameEngineLearner/goldbach-proofs/blob/ab5ca854283aae82e6612688ba384c5e93b3bf8e/lean/Conjectures/Goldbach/Vdp2CompositeConductorWaring.lean#L1045-L1101

   ```lean
   ∀ (b : ℕ) (hb : 2 ≤ b) (A A0 : Finset (Fin b)) (d1 d2 : Fin b), d1 ∈ A → d2 ∈ A → Nat.Coprime ((d1.1 : ℤ) - (d2.1 : ℤ)).natAbs b → A0.Nonempty → (∀ a0 ∈ A0, Nat.Coprime a0.1 b) → (∀ (χ : DirichletCharacter ℂ b), χ ≠ 1 → ∃ a1 ∈ A0, ∃ a2 ∈ A0, χ (a1.1 : ZMod b) ≠ χ (a2.1 : ZMod b)) → (∃ (C η : ℝ), 0 < C ∧ 0 < η ∧ ∀ (k : ℕ) (hk : 1 ≤ k) (χ : DirichletCharacter ℂ (b ^ k)), χ ≠ 1 → let E := (Finset.range (b ^ k)).filter (fun x => ⟨x % b, Nat.mod_lt _ (by omega)⟩ ∈ A0 ∧ ∀ j : Fin (k - 1), ⟨(x / b ^ (j.1 + 1)) % b, Nat.mod_lt _ (by omega)⟩ ∈ A); ‖∑ x ∈ E, χ (x : ZMod (b ^ k))‖ ≤ C * ((DirichletCharacter.conductor χ : ℕ) : ℝ) ^ (-η) * (E.card : ℝ)) ∧ (∃ (s0 : ℕ), 1 ≤ s0 ∧ ∀ (s : ℕ), s0 ≤ s → ∀ (k : ℕ) (hk : 1 ≤ k) (c : ZMod (b ^ k)), IsUnit c → let E := (Finset.range (b ^ k)).filter (fun x => ⟨x % b, Nat.mod_lt _ (by omega)⟩ ∈ A0 ∧ ∀ j : Fin (k - 1), ⟨(x / b ^ (j.1 + 1)) % b, Nat.mod_lt _ (by omega)⟩ ∈ A); let count := (Finset.univ.filter (fun tup : Fin s → {x // x ∈ E} => (∏ i : Fin s, ((tup i).1 : ZMod (b ^ k))) = c)).card; |(count : ℝ) - ((E.card : ℝ) ^ s / (Nat.totient (b ^ k) : ℝ))| ≤ (1 / 2) * ((E.card : ℝ) ^ s / (Nat.totient (b ^ k) : ℝ)))
   ```
