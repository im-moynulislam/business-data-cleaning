"""Records a problem on a row as reject, review or flag."""


def record_problem(rejects, reviews, flags, rows, reason, action):
    if action == "ignore":
        return
    target = {"reject": rejects, "review": reviews, "flag": flags}[action]
    for row in rows:
        target[row].append(reason)
