Complete the module `/app/stats.py`. It already defines four functions that raise `NotImplementedError`.
Implement them with the standard library only:

1. `mean(values)` - the arithmetic mean of a non-empty list of numbers, as a float.
2. `median(values)` - the median of a non-empty list of numbers (for an even count, the mean of the two middle
   values, as a float).
3. `mode(values)` - the most frequent value of a non-empty list; when several values tie, the smallest of them.
4. `zscores(values)` - a list with `(x - mean) / sd` for each value, where `sd` is the population standard deviation;
   when `sd` is 0, every z-score is 0.0.

Do not rename the module or the functions. Each function is graded separately.
