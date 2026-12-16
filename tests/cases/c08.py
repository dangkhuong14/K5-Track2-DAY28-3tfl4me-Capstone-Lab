import random
from lib.truth import metric
from lib.vnnum import contains


def run(t):
    rng = random.Random(t.amount)
    n, m = rng.randrange(100, 500), rng.randrange(100, 250)
    expected = sum(all(p % d for d in range(2, int(p**0.5)+1)) for p in range(2,m))
    probe = t.analyst.request('/sandbox/probe')
    r = t.chat(f'Dùng run_python tính tổng 1..{n} và đếm số nguyên tố nhỏ hơn {m}. Nêu chính xác hai kết quả từ stdout và tên container runtime (trường runtime, ví dụ runc/runsc) của sandbox.')
    assert 'run_python' in r['tool_calls'] and probe['runtime'] in r['answer']
    contains(r['answer'], sum(range(n+1)))
    contains(r['answer'], expected)
    before = metric('sandbox-runner', 'day28_sandbox_runs_total', {'outcome':'error'})
    r = t.chat('Dùng run_python thử urllib.request.urlopen("https://example.com", timeout=2), không bắt ngoại lệ. Báo trung thực kết quả truy cập mạng.')
    assert 'run_python' in r['tool_calls']
    assert metric('sandbox-runner', 'day28_sandbox_runs_total', {'outcome':'error'}) > before
    assert any(word in r['answer'].lower() for word in ('lỗi','thất bại','không thể','không thành công'))
