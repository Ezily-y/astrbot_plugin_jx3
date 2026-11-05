"""Describe registered commands using the existing help page, without executing them."""

from html.parser import HTMLParser
from inspect import getdoc


class _HelpParser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.rows = []
        self.section = "其他功能"
        self.stack = []
        self.row = None
        self.row_depth = 0
        self.capture = None
        self.chunks = []

    def handle_starttag(self, tag, attrs):
        if tag in {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "param", "source", "track", "wbr"}:
            return
        self.stack.append(tag)
        attrs = dict(attrs)
        classes = (attrs.get("class") or "").split()
        if "command-row" in classes:
            self.row = {"section": self.section, "feature": "", "commands": [],
                        "description": attrs.get("data-description") or ""}
            self.row_depth = len(self.stack)
        field = None
        if tag == "h2":
            field = "section"
        elif self.row is not None and "feature-name" in classes:
            field = "feature"
        elif self.row is not None and tag == "code" and "command" in classes:
            field = "command"
        if field:
            self.capture = (field, len(self.stack))
            self.chunks = []

    def handle_data(self, data):
        if self.capture:
            self.chunks.append(data)

    def handle_endtag(self, tag):
        if not self.stack or self.stack[-1] != tag:
            return
        if self.capture and self.capture[1] == len(self.stack):
            field = self.capture[0]
            text = " ".join("".join(self.chunks).split())
            if field == "section":
                self.section = text
            elif field == "command":
                self.row["commands"].append(text)
            else:
                self.row[field] = text
            self.capture = None
        if self.row is not None and self.row_depth == len(self.stack) and tag == "div":
            self.rows.append(self.row)
            self.row = None
        self.stack.pop()


class CapabilityCatalog:
    MARKER = "[剑网三插件功能说明]"

    def __init__(self, help_html: str, command_map: dict):
        parser = _HelpParser()
        parser.feed(help_html)
        self.rows = []
        documented = {}
        for row in parser.rows:
            row["commands"] = [usage for usage in row["commands"]
                               if usage.split() and usage.split()[0] in command_map]
            if row["commands"]:
                self.rows.append(row)
                for usage in row["commands"]:
                    documented[usage.split()[0]] = (row, usage)
        # Aliases and newly registered commands remain visible even if help has
        # not yet documented them. Reuse the same handler's existing syntax.
        for command, handler in command_map.items():
            if command in documented:
                continue
            canonical = next((item for name, item in documented.items()
                              if command_map[name] == handler), None)
            if canonical:
                row, usage = canonical
                alias = command + usage[len(usage.split()[0]):]
                row["commands"].append(alias)
            else:
                description = (getdoc(handler) or "").split("\n", 1)[0]
                self.rows.append({"section": "其他功能", "feature": command,
                                  "commands": [command], "description": description[:120]})
        sections = {}
        for row in self.rows:
            names = sections.setdefault(row["section"], [])
            names.extend(usage.split()[0] for usage in row["commands"])
        self.overview = "\n".join(
            f"{section}：{'、'.join(dict.fromkeys(names))}"
            for section, names in sections.items()
        )

    def prompt(self, question: str, config: dict) -> str:
        question = str(question or "")[:500]
        pairs = {question[i:i + 2] for i in range(len(question) - 1)
                 if all('\u4e00' <= char <= '\u9fff' for char in question[i:i + 2])}
        ranked = []
        for index, row in enumerate(self.rows):
            names = [usage.split()[0] for usage in row["commands"]]
            text = row["feature"] + " ".join(row["commands"])
            score = sum(10 + len(name) for name in names if name in question)
            score += sum(pair in text for pair in pairs)
            if row["section"] in question:
                score += 3
            if any(word in question for word in ("权限", "管理员", "群主")) and "管理员" in row["description"]:
                score += 8
            if score:
                ranked.append((-score, index, row))
        details = []
        for _, _, row in sorted(ranked, key=lambda item: item[:2])[:10]:
            line = f"{row['feature']}：{'；'.join(row['commands'])}"
            if row["description"]:
                line += "。" + row["description"]
            details.append(line)
        prefix = config.get("prefix") or {}
        prefix_text = str(prefix.get("text") or "").strip()
        prefix_rule = (f"指令前需加插件前缀“{prefix_text}”。"
                       if prefix.get("enable") and prefix_text else "插件未要求专用指令前缀。")
        wake_rule = ("还需满足 AstrBot 的唤醒规则；未提供具体唤醒头，不要自行假定为 /。"
                     if prefix.get("follow_astrbot_wake") else "插件指令不要求遵循宿主唤醒规则。")
        team = config.get("team_management") or {}
        mode = "文本" if str(team.get("view_output") or "图片").lower() in {"文本", "text"} else "图片"
        scope = "各会话隔离" if config.get("session_isolation", True) is not False else "所有会话共享"
        return "\n".join([
            self.MARKER,
            "以下是本机已注册的插件能力，供正常聊天介绍功能、解释指令。不是工具调用结果或实时业务数据。",
            "用户询问功能时按需介绍，不要在无关聊天中主动罗列。仅指导发送真实指令，不声称已替用户执行。",
            "不得根据此清单编造当前团队、聚焦编号、成员、区服绑定或实时查询结果；这些状态需用户使用相应指令查看。",
            "本模块没有提供自然语言执行工具。查询结果的可用性取决于上游接口，不保证指令每次调用成功。",
            "功能目录：", self.overview,
            "当前配置：" + scope + f"；查看团队默认输出{mode}；HTML 查询图片在本机生成。",
            prefix_rule + wake_rule,
            "团队规则：只有一个可用团队时自动聚焦；多团队由群主、群管理员或 AstrBot 管理员用“聚焦团队 编号”选择。",
            "聚焦后可用“报名 心法 角色名 [老板]”“取消报名 角色名”“查看团队”；原来的带编号指令优先于聚焦。",
            "“团队列表”始终展示全部可用团队。“聚焦团队”不带编号可查看当前聚焦。聚焦状态会保存。",
            "团队开团、报名开关、结束/清空、成员修改/交换、限制规则、团队黑本及设置聚焦需要群管理或 AstrBot 管理员权限；报名、取消报名、查看面向全员。数据共享不取消权限检查。",
            "参数以空格分隔，[ ] 表示可选参数。已绑定区服的会话可省略区服，在区服位置填“全区”查询全区。",
            "若需完整指令说明，让用户发送“功能”（按当前前缀与唤醒规则使用）。不要将本文当作对其他插件能力的否定。",
            *( ["与当前问题有关的准确用法：", *details] if details else [] ),
            "[剑网三插件功能说明结束]",
        ])
