import re

C = lambda p, flags=0: re.compile(p, flags)

CODE_EXT = {
    "py", "js", "jsx", "ts", "tsx", "mjs", "cjs", "mts", "cts", "go", "rs", "java", "kt", "kts", "cs", "rb", "php",
    "swift", "scala", "c", "cc", "cpp", "h", "hpp", "vue", "svelte", "dart", "ex", "exs", "sh", "sql", "lua",
}
TS_EXT = {"ts", "tsx", "mts", "cts", "vue", "svelte"}
DOC_EXT = {"md", "mdx", "txt", "rst", "adoc"}
NON_DOC = C(r"^(CMakeLists|requirements[\w.-]*|constraints[\w.-]*|robots|humans|ads|app-ads|llms|security)\.txt$|LICEN[CS]E|NOTICE|COPYING", re.I)
LOCKFILE = C(r"(^|/)(package-lock\.json|npm-shrinkwrap\.json|pnpm-lock\.yaml|yarn\.lock|bun\.lockb?|Cargo\.lock|go\.sum|poetry\.lock|uv\.lock|Pipfile\.lock|Gemfile\.lock|composer\.lock|Podfile\.lock|pubspec\.lock|[\w.-]+\.lock)$")


SNAPSHOT_DIR = C(r"(^|/)(__snapshots__|snapshots|[\w.-]+-snapshots)/")


def omitted_from_size(path):
    """Lockfiles and snapshot baselines (in a __snapshots__, snapshots or *-snapshots folder) do not count toward a
    change's size for route and G17. A code file is never a baseline, whatever folder it sits in."""
    return bool(LOCKFILE.search(path) or (SNAPSHOT_DIR.search(path) and path.rsplit(".", 1)[-1] not in CODE_EXT))


CONFIG_EXT = {"json", "jsonc", "toml", "cfg", "ini", "yaml", "yml"}
COMPOSE = C(r"(^|/)(docker-)?compose[\w.-]*\.ya?ml$")

SKIP = C(r"\.(skip|only|skipIf|runIf|fails|failing)\s*\(|\b(xit|fit|xdescribe|fdescribe|xtest)\s*\(|@pytest\.mark\.(skip|skipif|xfail|flaky)\b"
         r"|pytest\.(skip|xfail|importorskip)\(|\bskipTest\(|expectedFailure|\bSkipTest\b|\bt\.Skip(Now|f)?\(|#\[ignore\]"
         r"|@Disabled\b|@Ignore\b|\b(it|test)\.todo\(|unittest\.skip|\bskip\s*:\s*true")
SUPPRESS = C(r"@ts-(ignore|nocheck|expect-error)|eslint-disable|biome-ignore|\bnoqa\b|type:\s*ignore|pyright:\s*ignore|pylint:\s*disable"
             r"|#\s*nosec\b|//\s*nolint|#!?\[allow\(|@SuppressWarnings|@Suppress\(|#pragma warning disable|rubocop:disable"
             r"|istanbul ignore|c8 ignore|pragma: no cover|pragma: no mutate|Stryker disable|contextlib\.suppress\(")
TS_ANY = C(r"\bas\s+any\b|:\s*any\b|\bas unknown as\b")
SWALLOW = C(r"catch\s*(\([^)]*\))?\s*\{\s*(/\*.*?\*/\s*)?\}|except\s*([\w.]+(\s+as\s+\w+)?)?\s*:\s*pass\b"
            r"|\.catch\(\s*\(?\s*\w*\s*\)?\s*=>\s*(\{\s*\}|undefined|null)\s*\)|^\s*_\s*=\s*err\b")
EXCEPT_OPEN = C(r"^\s*(except\b.*:|.*\bcatch\s*(\(.*\))?\s*\{)\s*$")
EXCEPT_BODY = C(r"^\s*(pass|\}|\.\.\.)\s*$")
EXPECTED_EXC = C(r"^\s*except\s+(?!(Exception|BaseException)\b)[A-Z]\w*(\s+as\s+\w+)?\s*:\s*$")

EXACT = C(r"\.(toBe|toEqual|toStrictEqual|toMatchObject|toHaveLength|toHaveBeenCalledWith|toContainEqual)\(|assertEqual|assert_eq!"
          r"|assertEquals|assertThat\(.*\)\.isEqualTo|\bassert\s+.+\s*(==|!=|<|>|\bin\b)|\.Equal\(|\.to\.(equal|eql|deep)")
LOOSE = C(r"toBeTruthy|toBeDefined|not\.toBeNull|not\.toBeUndefined|toBeFalsy|assertTrue|assertIsNotNone|assertIsNone"
          r"|is_some\(\)|is_ok\(\)|expect\.anything|\.NotNil\(|toBeInstanceOf|\.to\.exist|\bassert\s+[\w.()\[\]]+\s*$")
TEST_DEF = C(r"^\s*(async\s+)?(def test_\w+|it\s*\(|test\s*\(|func Test\w+|#\[test\]|@Test\b|@ParameterizedTest\b|fn test_\w+)")

LOOSEN = C(r"continue-on-error:\s*true|allow_failure:\s*true|--passWithNoTests|--exit-zero|\bset \+e\b"
           r"|retryTimes|--reruns|@flaky\b|rerunfailures|if:\s*\$?\{?\{?\s*always\(\)|--no-verify|\.retries\(\s*[1-9]")
RETRIES = C(r"""["']?\b(retries|retry|maxRetries|reruns)["']?\s*[:=]\s*(?!0\b|false\b)\S""")
OR_TRUE = C(r"\b(test|tests|lint|check|pytest|jest|vitest|tsc|eslint|ruff|mypy|pyright|cargo|go\s+vet|playwright|mocha|rspec|phpunit|gradle|mvn)\b.*\|\|\s*(true|:|exit 0)\b")
NUM_KEY = C(r"""["']?([\w.-]*(fail_under|fail-under|threshold|branches|lines|functions|statements|minimum|min_\w+|break|mutation\w*|"""
            r"""max-warnings|maxWarnings|max_warnings|timeout|testTimeout))["']?\s*[:=]\s*(\d+(\.\d+)?)\b""")
HIGHER_IS_LOOSER = ("max-warnings", "maxwarnings", "max_warnings", "timeout", "testtimeout")
BACK_TO_DEFAULT = ("timeout", "testtimeout")  # removing a timeout restores the tool's shorter default; removing a cap means none
RULE_LEVEL = C(r"""["']([@\w/-]+)["']\s*:\s*\[?\s*["']?(error|warn|off|0|1|2)["']?\s*(?=[,\]}]|$)""")
STRICT_ON = C(r"""["']?\b(strict|noImplicitAny|strictNullChecks|noUncheckedIndexedAccess|strict_optional|disallow_untyped_defs|warn_unused_ignores)["']?\s*[:=]\s*(true|True)\b""")
STRICT_OFF = C(r"""["']?\b(strict|noImplicitAny|strictNullChecks|noUncheckedIndexedAccess|strict_optional|disallow_untyped_defs|warn_unused_ignores)["']?\s*[:=]\s*(false|False)\b|\bignore_errors\s*=\s*true""")
SCRIPT = C(r"""^\s*["'](test|lint|typecheck|type-check|check|ci)["']\s*:\s*["']([^"']*)["']""")

TEST_MODE = C(r"NODE_ENV\s*[!=]==?\s*['\"]test|['\"]test['\"]\s*[!=]==?\s*process\.env\.NODE_ENV|process\.env\.(JEST_WORKER_ID|VITEST)\b"
              r"|['\"]pytest['\"]\s+in\s+sys\.modules|PYTEST_CURRENT_TEST|testing\.Testing\(\)|(APP|RAILS|RACK)_ENV.{0,6}['\"]test"
              r"|cfg!\(test\)|\bif\s*\(?\s*(isTest|IS_TEST|is_test)\b")
JS_MOCK = C(r"""\b(vi|jest)\.(mock|doMock)\(\s*['"]([^'"]+)['"]""")
PY_PATCH = C(r"""\bpatch(\.object)?\(\s*['"]([\w.]+)['"]""")

TODO = C(r"\b(TODO|FIXME|XXX|HACK)\b")
TODO_REF = C(r"\b(TODO|FIXME|XXX|HACK)\b\s*[(:]\s*(#\d+|[A-Z][A-Z0-9]+-\d+|https?://)|https?://|#\d+")
HISTORY = C(r"^(previously|now\b|changed\b|added\b|fixed\b|no longer|updated\b|removed\b|refactored\b|moved\b|new:|was\b|used to\b)", re.I)
CODEISH = C(r"[;{}]\s*$|^\s*(if|for|while|return|const|let|var|def|import|from|function|print|console\.log)\b.*[(=;]")
BANNER = C(r"^[\s#/*=\-_~]{0,4}([=\-_~*#/])\1{7,}")

LAZY = C(r"TODO:?\s*implement|\braise\s+NotImplementedError|unimplemented!\(|todo!\(|throw new Error\(['\"]not implemented"
         r"|\.\.\.\s*(existing|rest of|remaining|same as)\b|rest of (the )?(code|implementation|file)|(//|#)\s*\.\.\.\s*$"
         r"|placeholder implementation|stub implementation")
ABSTRACT_CTX = C(r"abstractmethod|\babstract\b|\(.*\b(ABC|Protocol)\b.*\)\s*:|@overload")

SECRET = C(r"AKIA[0-9A-Z]{16}|-----BEGIN [A-Z ]*PRIVATE KEY-----|sk_live_[0-9a-zA-Z]{10,}|ghp_[0-9A-Za-z]{30,}"
           r"|github_pat_[0-9A-Za-z_]{30,}|xox[bpas]-[0-9A-Za-z-]{10,}|AIza[0-9A-Za-z_-]{35}")
SECRET_ASSIGN = C(r"""(?i)(secret|token|passw(or)?d|api_?key|private_?key)(?!\w*_(URI|URL|ENDPOINT|PATH|FILE|ENABLED|NAME|ID|TTL|EXPIRY)\b)\w*["']?\s*[:=]\s*["'](?P<val>[^"'\s]{16,})["']""")
URI_VAL = C(r"^[a-z][\w+.-]*://(?![^/\s]*:[^/\s]*@)", re.I)
FAKE = C(r"(?i)example|dummy|fake|test|xxx|changeme|placeholder|your[_-]|<|\$\{|\{\{")
AUTH_BYPASS = C(r"verify\s*=\s*False|rejectUnauthorized:\s*false|InsecureSkipVerify:\s*true|permitAll\(\)|@AllowAnonymous"
                r"|csrf\(\)\.disable|\bskipAuth\b|\bauth:\s*false|NODE_TLS_REJECT_UNAUTHORIZED")

SHADOW_STEM = C(r"(_v\d+|_new|_old|_copy|_legacy|_backup|\.orig)$|^(legacy|new|old)_")
SHADOW_SYM = C(r"\b(def|function|class|const|let|func|fn|interface|type)\s+(\w+?)(_v\d+|V\d+|_new|New|_old|Old|Legacy|_legacy)\b")
ABSTRACT = C(r"^\s*(export\s+)?(abstract\s+class|trait|interface)\s+([A-Z]\w*)|^\s*class\s+([A-Z]\w*)\s*\(.*\b(Protocol|ABC)\b")
ROLE_NAME = C(r"^I[A-Z]|(Service|Repository|Repo|Provider|Strategy|Factory|Handler|Adapter|Gateway|Client|Manager)$")

PROOF = C(r"^\s*Proof:\s*(\S+)[ \t]*(.*)$", re.M)
PROOF_KINDS = {"failing-test", "repro", "measurement", "duplicate", "illegal-state", "bug-class", "change-cost", "dead-code", "spec"}
JUSTIFICATION = C(r"^\s*Justification:\s*\S", re.M)
