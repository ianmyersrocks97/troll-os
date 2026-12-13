from module import solve
assert solve(*['  TEST']) == 'test'
assert solve(*['x  ']) == 'x'
