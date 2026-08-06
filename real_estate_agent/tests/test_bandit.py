import math

from rl.bandit import ArmStats, is_bottom_quartile, rank_sources, ucb1_score


def test_untried_arm_has_infinite_score():
    arm = ArmStats(source_id=1, pulls=0, reward_sum=0.0)
    assert ucb1_score(arm, total_pulls=10) == math.inf


def test_untried_arms_rank_first():
    tried = ArmStats(source_id=1, pulls=10, reward_sum=8.0)
    untried = ArmStats(source_id=2, pulls=0, reward_sum=0.0)
    ranked = rank_sources([tried, untried], total_pulls=10)
    assert ranked[0].source_id == 2


def test_higher_mean_reward_ranks_higher_with_equal_pulls():
    good = ArmStats(source_id=1, pulls=20, reward_sum=16.0)   # mean 0.8
    bad = ArmStats(source_id=2, pulls=20, reward_sum=2.0)     # mean 0.1
    ranked = rank_sources([good, bad], total_pulls=40)
    assert ranked[0].source_id == 1


def test_exploration_bonus_favors_less_pulled_arm_when_means_are_close():
    frequently_pulled = ArmStats(source_id=1, pulls=100, reward_sum=50.0)  # mean 0.5
    rarely_pulled = ArmStats(source_id=2, pulls=2, reward_sum=1.0)         # mean 0.5
    score_frequent = ucb1_score(frequently_pulled, total_pulls=102)
    score_rare = ucb1_score(rarely_pulled, total_pulls=102)
    assert score_rare > score_frequent


def test_mean_reward_property():
    arm = ArmStats(source_id=1, pulls=4, reward_sum=2.0)
    assert arm.mean_reward == 0.5
    empty = ArmStats(source_id=2, pulls=0, reward_sum=0.0)
    assert empty.mean_reward == 0.0


def test_bottom_quartile_detection():
    arms = [
        ArmStats(source_id=1, pulls=10, reward_sum=9.0),   # 0.9
        ArmStats(source_id=2, pulls=10, reward_sum=7.0),   # 0.7
        ArmStats(source_id=3, pulls=10, reward_sum=3.0),   # 0.3
        ArmStats(source_id=4, pulls=10, reward_sum=0.5),   # 0.05 - worst
    ]
    worst = arms[3]
    best = arms[0]
    assert is_bottom_quartile(worst, arms, min_pulls=5) is True
    assert is_bottom_quartile(best, arms, min_pulls=5) is False


def test_bottom_quartile_requires_minimum_history():
    arms = [
        ArmStats(source_id=1, pulls=2, reward_sum=0.0),
        ArmStats(source_id=2, pulls=10, reward_sum=9.0),
        ArmStats(source_id=3, pulls=10, reward_sum=7.0),
        ArmStats(source_id=4, pulls=10, reward_sum=5.0),
    ]
    # arm 1 hasn't been pulled enough times to judge yet
    assert is_bottom_quartile(arms[0], arms, min_pulls=5) is False
