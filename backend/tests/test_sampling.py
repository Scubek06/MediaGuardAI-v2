from app.agents.audience import representative_sample


def test_sample_reflects_low_like_majority() -> None:
    comments = [
        dict(
            external_comment_id=str(i),
            language="en",
            sentiment="positive" if i < 40 else "negative",
            likes=100 if i < 40 else 0,
        )
        for i in range(200)
    ]
    sample = representative_sample(comments)
    assert len(sample) == 40
    assert sum(c["sentiment"] == "negative" for c in sample) == 32
    assert representative_sample(comments[::-1]) == sample
    assert representative_sample(comments[:3]) == comments[:3]
