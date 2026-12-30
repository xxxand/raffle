from raffle_assistant.lists import hash_password, verify_password


def test_password_hash_is_salted_and_verifiable():
    first = hash_password("抽签助手密码")
    second = hash_password("抽签助手密码")
    assert first != second
    assert verify_password("抽签助手密码", first)
    assert not verify_password("错误密码", first)
