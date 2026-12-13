def solve(s):
    return sum(ch in "aeiou" for ch in s[:1])
