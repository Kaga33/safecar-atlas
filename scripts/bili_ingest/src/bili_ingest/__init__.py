"""B 站汽车安全内容采集与清洗工具。

把 B 站专栏（含合集）与视频内容，转换成符合 safecar-atlas
`src/types/car.ts` 数据结构的草稿 JSON，输出到 `data/drafts/`。

生产数据 `src/data/cars.json` 全程只读，本包不会写入该文件。
"""

__version__ = "0.1.0"

# 草稿文档版本，便于后续审核脚本识别
DRAFT_SCHEMA_VERSION = "1.0.0"
