by
  classical
  exact ∀ (n : ℕ) (a : Fin 3 → Fin n → ℕ) (A : Finset (Fin n)),
    let S := fun (i : Fin n) (r : Fin 3) =>
      Finset.univ.filter (fun j => a r j = a r i ∧ j ≠ i)
    (∀ i ∈ A, ∀ r, 6 ≤ (S i r).card) →
    let u := fun i r => 1 / ((S i r).card : ℝ)
    let b := fun i => ∑ r, u i r
    let p := fun i r j => if j ∈ S i r then u i r else 0
    let w := fun i (x : Fin 3 → Fin n) => ∏ r, p i r (x r)
    let g := fun i (x : Fin 3 → Fin n) => if Function.Injective x then w i x else 0
    let M := fun i => ∑ x : Fin 3 → Fin n, g i x
    let z := fun i (D : Finset (Fin 3)) (x : Fin 3 → Fin n) (r : Fin 3) =>
      if r ∈ D then x r else i
    ∀ (d : Fin n → ℂ) (κ : ℕ)
    (F : ℕ → Fin n → Fin n → ℂ) (H : Fin n → ℕ → Fin n → ℂ)
    (K : Fin n → Fin n → ℕ → ℂ) (G : (Fin 3 → Fin n) → ℤ), 1 ≤ κ →
    let lattice := fun v : ℤ => (2 : ℂ)^κ * (v : ℂ)
    let E := fun x : Fin 3 → Fin n =>
      (if x 0 = x 1 ∧ x 1 = x 2 then d (x 0) else 0) -
      (F (a 0 (x 0)) (x 1) (x 2) + H (x 0) (a 1 (x 1)) (x 2) +
       K (x 0) (x 1) (a 2 (x 2))) - lattice (G x)
    ∀ i ∈ A, 1 - b i ≤ M i ∧ 1 / 2 ≤ M i ∧
      (∀ x, g i x / M i ≤ 2 * w i x) ∧
      (∀ (D : Finset (Fin 3)) (y : Fin 3 → Fin n),
        (∑ x, if z i D x = y then g i x / M i else 0) ≤
          2 * (∑ x, if z i D x = y then w i x else 0)) ∧
      (∀ x, 0 < g i x →
        Metric.infDist (d i) (Set.range lattice) ≤
          ∑ D : Finset (Fin 3), ‖E (z i D x)‖)