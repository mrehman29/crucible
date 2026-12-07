from suites.s6_efficiency.vram_sampler import sample


def test_nvidia_fixture_and_missing_tool() -> None:
    def fixture(_argv: list[str]) -> tuple[int, str]:
        return (0, "0, 123, 2048\n")

    value = sample(fixture)
    assert value["gpu"][0]["used_mb"] == 123
    assert sample(lambda _argv: (1, ""))["source"] == "unavailable"
