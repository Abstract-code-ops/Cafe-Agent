import pytest

from cafe_agent.turns import is_noise_only


@pytest.mark.parametrize("text", ["", "Uh.", "um, uh", "[cough]", "(coughs) hmm", "<noise>", "Ahem.", "mm"])
def test_coughs_and_fillers_are_noise(text):
    assert is_noise_only(text)


@pytest.mark.parametrize("text", ["Mm-hm.", "uh-huh", "Yeah.", "um, a latte", "huh?", "no", "[cough] a large one"])
def test_real_words_are_kept(text):
    assert not is_noise_only(text)
