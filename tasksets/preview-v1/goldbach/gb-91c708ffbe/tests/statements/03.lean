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