from kitten_sidecar.chunking import chunk_text, split_sentences


def test_split_sentences_basic():
    text = "Hello there. How are you? I am fine!"
    assert split_sentences(text) == ["Hello there.", "How are you?", "I am fine!"]


def test_split_sentences_no_terminal_punctuation():
    text = "just one fragment with no ending punctuation"
    assert split_sentences(text) == [text]


def test_split_sentences_empty():
    assert split_sentences("") == []
    assert split_sentences("   ") == []


def test_chunk_text_none_strategy_keeps_whole_text():
    text = "Sentence one. Sentence two."
    assert chunk_text(text, "none") == [text]


def test_chunk_text_sentence_strategy_splits():
    text = "Sentence one. Sentence two."
    assert chunk_text(text, "sentence") == ["Sentence one.", "Sentence two."]
