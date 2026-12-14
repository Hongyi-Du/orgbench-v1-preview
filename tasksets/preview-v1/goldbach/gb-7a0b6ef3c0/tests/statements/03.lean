by
    classical
    exact ∀ (R : Type) [CommRing R] [IsDomain R] [IsNoetherianRing R],
      (∃ m : ℕ → Ideal R, (∀ k, (m k).IsMaximal) ∧ Function.Injective m) →
      ∀ f : Polynomial R, 1 ≤ f.degree →
        ∃ g h : Polynomial R, Irreducible g ∧ Irreducible h ∧
          g.degree = f.degree ∧ h.degree = f.degree ∧ f = g + h