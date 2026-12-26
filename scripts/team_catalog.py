"""Check a team's source catalog without rebasing drafts or rewriting a review file."""
import re
import subprocess

from catalog_guard import CATALOG, _json_values_equal, catalog_image_references, digest, loads_strict


def review_catalog(doc, current, root, source_ref=None):
    """Return the exact original catalog. Only carry an unchanged existing car across releases."""
    current = current.replace(b"\r\n", b"\n")
    if not source_ref:
        if doc["catalogSha256"] != digest(current):
            raise ValueError("目录摘要不匹配。请核对原目录，已有车型修订可用 --source-ref 指定原提交。")
        return current
    if not re.fullmatch("[a-f0-9]{7,40}", source_ref):
        raise ValueError("请使用协作目录的 Git 提交号")

    def git(*args):
        return subprocess.check_output(["git", "--no-replace-objects", *args], cwd=root, stderr=subprocess.DEVNULL)

    try:
        ref = git("rev-parse", "--verify", source_ref + "^{commit}").decode().strip()
        git("merge-base", "--is-ancestor", ref, "HEAD")
        original = git("show", ref + ":" + CATALOG).replace(b"\r\n", b"\n")
    except subprocess.CalledProcessError:
        raise ValueError("协作目录必须来自当前分支已有的提交") from None
    if digest(original) != doc["catalogSha256"]:
        raise ValueError("指定提交与变更单的目录摘要不匹配")
    if doc["kind"] != "edit_car":
        raise ValueError("跨目录只支持已有车型修订，请按原申请逐项核对")

    def target(raw):
        matches = [car for car in loads_strict(raw)["cars"] if car["id"] == doc["target"]]
        if len(matches) != 1:
            raise ValueError("原目录与当前目录必须能唯一定位同一车型")
        return matches[0]

    car = target(original)
    if not _json_values_equal(car, target(current)):
        raise ValueError("原车型资料已变化，请逐项复核，不可直接套用旧稿")
    paths = [path for path, _ in catalog_image_references(car)]
    if paths and git("diff", "--name-only", ref, "--", *paths):
        raise ValueError("原车型引用的图片已变化，请逐图复核")
    return original
