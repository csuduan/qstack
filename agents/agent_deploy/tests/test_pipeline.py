"""
Tests for agent_deploy.pipeline
"""

from agents.agent_deploy.pipeline import DeploymentPipeline, DeployStage


def test_review_to_paper():
    pipeline = DeploymentPipeline()
    pipeline.start_review("rb_test")
    state = pipeline.complete_review("rb_test", passed=True)

    assert state.stage == DeployStage.PAPER_TRADE
    assert state.review_passed is True


def test_review_fail():
    pipeline = DeploymentPipeline()
    pipeline.start_review("rb_test")
    state = pipeline.complete_review("rb_test", passed=False, error="unsafe import")

    assert state.review_passed is False
    assert state.error == "unsafe import"


def test_paper_to_live_immediately():
    pipeline = DeploymentPipeline(paper_trade_days=0)
    pipeline.start_review("rb_test")
    pipeline.complete_review("rb_test", passed=True)
    state = pipeline.check_paper_trade("rb_test")

    assert state.stage == DeployStage.LIVE


def test_skip_paper():
    pipeline = DeploymentPipeline()
    pipeline.start_review("rb_test")
    pipeline.complete_review("rb_test", passed=True)
    state = pipeline.promote_to_live("rb_test")

    assert state.stage == DeployStage.LIVE


def test_rollback():
    pipeline = DeploymentPipeline()
    pipeline.start_review("rb_test")
    pipeline.complete_review("rb_test", passed=True)
    pipeline.promote_to_live("rb_test")

    state = pipeline.rollback("rb_test")
    assert state.stage == DeployStage.ROLLBACK
