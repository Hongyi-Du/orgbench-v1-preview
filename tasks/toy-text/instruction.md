Complete the module `/app/textkit.py`. It already defines four functions that raise `NotImplementedError`.
Implement them with the standard library only. A "word" is a maximal run of letters, digits or apostrophes; words are
compared in lower case.

1. `word_count(text)` - the number of words in `text`.
2. `top_words(text, n)` - the `n` most frequent words as a list of `(word, count)` pairs, most frequent first; ties are
   broken alphabetically.
3. `reverse_words(text)` - the words of `text` in reverse order, joined by single spaces (original case kept).
4. `is_pangram(text)` - True when every letter a-z appears in `text` (case-insensitive).

Do not rename the module or the functions. Each function is graded separately.
