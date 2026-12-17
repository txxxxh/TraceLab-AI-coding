def summarize(scores):
    """非空有限实数序列 -> (均值, 最小值, 总体标准差)，非法值抛 ValueError。"""
    raise NotImplementedError


def choose(rows):
    """输入 (策略ID, 各场景效用列表) 序列，返回稳健得分最高的 ID。"""
    raise NotImplementedError
