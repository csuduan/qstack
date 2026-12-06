"""
代码审查流水线

检查项：
- 静态分析：bandit（高危漏洞）
- 安全扫描：semgrep（禁止导入、网络请求）
- 风格检查：ruff / black
- 接口兼容：尝试加载策略并验证继承 StrategyInterface
"""

import ast
import subprocess
from dataclasses import dataclass, field
from pathlib import Path


@dataclass
class ReviewIssue:
    tool: str
    severity: str  # high | medium | low
    message: str
    file: str = ""
    line: int = 0


@dataclass
class ReviewResult:
    passed: bool
    issues: list[ReviewIssue] = field(default_factory=list)


class CodeReviewer:
    """策略代码审查器"""

    def __init__(self, python_executable: str = "python"):
        self.python_executable = python_executable

    def review(self, strategy_dir: Path) -> ReviewResult:
        """对策略目录执行完整审查"""
        issues: list[ReviewIssue] = []

        strategy_py = strategy_dir / "strategy.py"
        if not strategy_py.exists():
            return ReviewResult(
                passed=False, issues=[ReviewIssue("check", "high", "strategy.py 不存在", str(strategy_dir))]
            )

        code = strategy_py.read_text(encoding="utf-8")

        issues.extend(self._check_forbidden_imports(code, str(strategy_py)))
        issues.extend(self._check_network_requests(code, str(strategy_py)))
        issues.extend(self._check_interface_compatibility(code, str(strategy_py)))
        issues.extend(self._run_bandit(strategy_py))
        issues.extend(self._run_semgrep(strategy_py))
        issues.extend(self._run_ruff(strategy_py))

        high_issues = [i for i in issues if i.severity == "high"]
        return ReviewResult(passed=len(high_issues) == 0, issues=issues)

    def _check_forbidden_imports(self, code: str, file: str) -> list[ReviewIssue]:
        """检查禁止导入"""
        forbidden = {"os.system", "subprocess", "socket", "requests"}
        issues = []
        try:
            tree = ast.parse(code)
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    for alias in node.names:
                        if alias.name in forbidden:
                            issues.append(
                                ReviewIssue(
                                    tool="security",
                                    severity="high",
                                    message=f"禁止导入: {alias.name}",
                                    file=file,
                                    line=getattr(node, "lineno", 0),
                                )
                            )
                elif isinstance(node, ast.ImportFrom):
                    module = node.module or ""
                    if module in forbidden or any(f"{module}.{alias.name}" in forbidden for alias in node.names):
                        issues.append(
                            ReviewIssue(
                                tool="security",
                                severity="high",
                                message=f"禁止导入: {module}",
                                file=file,
                                line=getattr(node, "lineno", 0),
                            )
                        )
        except SyntaxError as e:
            issues.append(ReviewIssue("syntax", "high", f"语法错误: {e}", file=file))
        return issues

    def _check_network_requests(self, code: str, file: str) -> list[ReviewIssue]:
        """检查网络请求"""
        issues = []
        if "urllib" in code or "http.client" in code:
            issues.append(
                ReviewIssue(
                    tool="security",
                    severity="medium",
                    message="检测到可能的网络请求代码",
                    file=file,
                )
            )
        return issues

    def _check_interface_compatibility(self, code: str, file: str) -> list[ReviewIssue]:
        """检查策略是否继承 StrategyInterface"""
        issues = []
        try:
            tree = ast.parse(code)
            found = False
            for node in ast.walk(tree):
                if isinstance(node, ast.ClassDef):
                    for base in node.bases:
                        if isinstance(base, ast.Name) and base.id == "StrategyInterface":
                            found = True
                            break
            if not found:
                issues.append(
                    ReviewIssue(
                        tool="interface",
                        severity="high",
                        message="策略类未继承 StrategyInterface",
                        file=file,
                        line=node.lineno if node else 0,
                    )
                )
        except SyntaxError as e:
            issues.append(ReviewIssue("syntax", "high", f"语法错误: {e}", file=file))
        return issues

    def _run_bandit(self, file: Path) -> list[ReviewIssue]:
        """运行 bandit 静态分析"""
        issues = []
        try:
            result = subprocess.run(
                ["bandit", "-f", "json", "-q", "-lll", str(file)],
                capture_output=True,
                text=True,
                timeout=30,
            )
            if result.returncode != 0 and result.stdout:
                import json

                data = json.loads(result.stdout)
                for item in data.get("results", []):
                    issues.append(
                        ReviewIssue(
                            tool="bandit",
                            severity="high" if item.get("issue_severity") == "HIGH" else "medium",
                            message=item.get("issue_text", ""),
                            file=item.get("filename", str(file)),
                            line=item.get("line_number", 0),
                        )
                    )
        except FileNotFoundError:
            issues.append(ReviewIssue("bandit", "low", "bandit 未安装，跳过检查", str(file)))
        except Exception as e:
            issues.append(ReviewIssue("bandit", "low", f"bandit 执行失败: {e}", str(file)))
        return issues

    def _run_semgrep(self, file: Path) -> list[ReviewIssue]:
        """运行 semgrep 安全扫描"""
        issues = []
        try:
            result = subprocess.run(
                ["semgrep", "--config=auto", "--json", "--quiet", str(file)],
                capture_output=True,
                text=True,
                timeout=60,
            )
            if result.stdout:
                import json

                data = json.loads(result.stdout)
                for item in data.get("results", []):
                    issues.append(
                        ReviewIssue(
                            tool="semgrep",
                            severity="medium",
                            message=item.get("extra", {}).get("message", ""),
                            file=item.get("path", str(file)),
                            line=item.get("start", {}).get("line", 0),
                        )
                    )
        except FileNotFoundError:
            issues.append(ReviewIssue("semgrep", "low", "semgrep 未安装，跳过检查", str(file)))
        except Exception as e:
            issues.append(ReviewIssue("semgrep", "low", f"semgrep 执行失败: {e}", str(file)))
        return issues

    def _run_ruff(self, file: Path) -> list[ReviewIssue]:
        """运行 ruff 风格检查"""
        issues = []
        try:
            result = subprocess.run(
                ["ruff", "check", str(file)],
                capture_output=True,
                text=True,
                timeout=30,
            )
            if result.returncode != 0:
                for line in result.stdout.splitlines():
                    if line.strip():
                        issues.append(
                            ReviewIssue(
                                tool="ruff",
                                severity="low",
                                message=line.strip(),
                                file=str(file),
                            )
                        )
        except FileNotFoundError:
            issues.append(ReviewIssue("ruff", "low", "ruff 未安装，跳过检查", str(file)))
        except Exception as e:
            issues.append(ReviewIssue("ruff", "low", f"ruff 执行失败: {e}", str(file)))
        return issues
