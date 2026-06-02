"""本地组件自检（无需 API Key）。"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core.router import EntryRouter
from config.settings import get_settings


def main() -> None:
    s = get_settings()
    docs = list(s.knowledge_dir.glob("*.txt"))
    print("=== 本地组件自检 ===")
    print(f"知识库目录: {s.knowledge_dir}")
    print(f"知识文档数: {len(docs)}")
    for d in docs:
        print(f"  - {d.name} ({d.stat().st_size} bytes)")

    print(f"EntryRouter 纯文本: {EntryRouter.has_image('hello')}")
    img_input = [
        {
            "role": "user",
            "content": [{"type": "input_image", "image_url": "data:image/png;base64,x"}],
        }
    ]
    print(f"EntryRouter 图片: {EntryRouter.has_image(img_input)}")

    try:
        s.validate()
        print("API Key: 已配置")
    except ValueError as e:
        print(f"API Key: 未配置 — {e}")


if __name__ == "__main__":
    main()
