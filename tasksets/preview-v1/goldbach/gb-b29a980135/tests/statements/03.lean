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
    ∀ η : Fin n → ℝ, (∀ i ∈ A, 0 ≤ η i) →
    let c := fun (D : Finset (Fin 3)) (y : Fin 3 → Fin n) =>
      ∑ i ∈ A, η i * (∑ x, if z i D x = y then g i x / M i else 0)
    let U := (Finset.univ : Finset (Finset (Fin 3))).erase ∅
    (∀ D ∈ U, D ≠ Finset.univ →
      (∑ y, (c D y)^2) ≤ 2 * (∑ i ∈ A, (η i)^2 * ∏ r ∈ D, u i r)) ∧
      (∑ y, (∑ D ∈ U, c D y)^2) ≤ 35 * (∑ i ∈ A, (η i)^2 * b i)