Recipe Reachability Probe 0.1.0
原创技术验证样品 / Original technical validation prototype

用途
在明确列出的初始原料与制作配方下，检查哪些物品在结构上可达，并列出应人工复核的循环组。没有客户验证、成交记录或盈利保证。代码、文档与示例使用AI辅助制作。

要求与运行
Python 3.10或更高版本；仅标准库；无需安装包、网络、API、账号或游戏引擎。
在解压目录运行：
  python recipe_probe.py examples/blocked_cycle.json
  python recipe_probe.py examples/reachable_cycle.json --json
  python recipe_probe.py examples/alternative_route.json
运行测试：
  python -B -m unittest -v test_recipe_probe
Windows安装Python后也可用 py 替代 python。此版本未打包为双击运行的exe，不含图形界面。

输入JSON
顶层必须恰好有items、seeds、recipes：
  items: 所有合法物品ID的数组。
  seeds: 初始可用物品ID的数组，可为空。
  recipes: 配方数组，每项必须恰好有id、output、inputs。
  id: 配方唯一字符串ID。
  output: 该配方产出的一个物品ID。
  inputs: 所需物品ID数组，可为空。每条配方要求所有输入同时可达。
物品与配方ID分属独立命名空间。ID区分大小写、保留前导零；001与1不同。
不自动修正输入：重复ID、重复种子、重复配方内材料、未知物品、未知字段、非字符串ID、边缘空白、控制字符或孤立Unicode代理码均报错。重复JSON属性、NaN/Infinity和不合法JSON也报错。UTF-8或带BOM的UTF-8均可读取。
限制：输入不超过2 MiB、物品最多5000、配方最多10000、材料关系最多100000；每个ID最多128字符。

模型与重要边界
每个物品视作无限、可重复使用；数量、物品消耗、制作时间、金钱、工具、等级、解锁条件、概率、多人交换及游戏脚本均不建模。
同一配方的多个材料为AND；同一产物的多个替代配方为OR。算法从种子和无材料配方开始，反复加入材料全部可达的配方产物，直至没有新增物品。
循环只提示人工复核，循环本身不是错误。有初始材料或外部替代配方时，循环内的物品仍可能全部可达。
“不可达”只表示在当前列出的结构与上述假设下没有推导路径；它不证明真实游戏中不能取得该物品。漏列商店、掉落、任务赠送等来源会导致结果与真实游戏不同。此工具不模拟实际可消耗库存，不证明数量足够，不证明游戏能运行、能通关、没有软锁或经济平衡合理。
报告包括所有items中未可达的条目，包含没有配方又未列作seed的原料；请先完整声明初始来源。

输出与退出码
输出写到终端；--json写机器可读JSON到stdout。程序自身不新建报告文件、不修改输入、不上传数据、不执行配方代码。只有你手动使用shell重定向时，shell才会创建相应输出文件。
  0: 所列物品均在此模型下可达；循环仍可能列为REVIEW。
  1: 至少一个所列物品在此模型下不可达。
  2: 输入无效或无法读取；不输出“通过”或可达性结论。
JSON含reachable_items、unreachable_items、available_recipes、blocked_recipes、unreachable_reasons、witness及cycle_groups。witness记录第一次推导某物品的种子或配方；不表示最短、最便宜或数量可行的制作计划。

合成示例预期
blocked_cycle.json：wood和plank可达；handle、blade、sword不可达。handle/blade是无种子循环。
reachable_cycle.json：water、ice、steam全部可达；water/ice仍列人工复核循环，不报不可达。
alternative_route.json：seed通过外部配方引导a/b循环，最终c可达，不能因为存在循环误报。
所有样例都是原创虚构数据，不是客户数据或游戏实测。

English summary
A read-only standard-library CLI for declared recipe reachability. Python 3.10+.
Inputs are a single UTF-8 JSON object with items, seeds and recipes. Each recipe has an id, one output and an inputs array. All ingredients of one recipe are required; alternative recipes are allowed. An empty-input recipe is a declared source. IDs remain exact strings.
The model ignores quantities, consumption, time, costs and game state. It computes the least fixed point of available item types, not a feasible inventory or production plan. Strongly connected ingredient/output groups are review information, never automatic proof of an impossible recipe.
Exit 0 means all declared items are reachable under the model; 1 means some are unreachable; 2 means invalid/unreadable input and no verdict. Reports go to stdout. No network, data upload, engine integration or automatic file changes. Shell output redirection is performed by your shell, not the tool.
The examples and tests use original synthetic data. AI assistance was used. No customer adoption, paid sales, engine runtime validation or commercial success has been established.

License
MIT license, see LICENSE.txt. No claim of exclusive copyright or exclusivity is made.
