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
    ∀ η : Fin n → ℝ, (∀ i ∈ A, 0 ≤ η i) →
    let c := fun x : Fin 3 → Fin n => ∑ i ∈ A, η i * (g i x / M i)
    (∀ j : Fin n, (∑ i ∈ A, p i 0 j) ≤ 1) ∧
      (∑ x : Fin 3 → Fin n, (c x)^2) ≤ 4 * (∑ i ∈ A, (η i)^2 * u i 1 * u i 2)