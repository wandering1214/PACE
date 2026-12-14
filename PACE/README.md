# PACE · 城市交通与可达性分析

PACE 用路网、人口栅格和兴趣点（POI）分析城市设施可达性、空间公平性和出行碳预算。个人出行模块根据起终点、交通方式和可用时间，计算途中可以到访的地点。双锚点潜在活动空间（PPA）的算法细节见 [方法说明](docs/PPA.md)。

**首次使用建议先运行离线示例。** 它只需要 Python 依赖，不需要地图密钥、原始信令或城市数据。仓库不附带真实城市数据，目前没有公开下载链接。

## 运行环境与安装

后端使用 Python、Flask 和 GeoPandas，本地验证环境为 Windows x64、Python 3.9.23。前端使用 Vue 3、Leaflet、MapLibre 和 Vite，需要 Node.js 20.19 以上的 20.x 版本或 22.12 及以上版本，以及 npm。下面的 PowerShell 命令从仓库根目录执行。

```powershell
py -3.9 -m venv .venv
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

也可以使用已配置的 Python 3.9 解释器代替 `py -3.9`。在 macOS 或 Linux 上，使用 `python3.9 -m venv .venv` 创建环境，将下文的解释器路径换成 `.venv/bin/python`。

## 复现一次双锚点实验

```powershell
.\.venv\Scripts\python.exe projects/WebGIS/example_ppa.py
```

[示例脚本](projects/WebGIS/example_ppa.py) 在内存中生成 8 个节点的有向步行路网和 4 个候选 POI。边的通行时间由示例指定。从 O 到 D 直达需要 30 秒。经过 X 或 Y 均需要 36 秒。F 是死路，R 无法从 O 抵达。运行结果应为

```text
30s: 0 reachable POIs []
36s: 2 reachable POIs ['X', 'Y']
```

试着修改脚本中的时间预算或边耗时，观察可达地点如何变化。示例只验证路网时间约束，不能用于推断真实城市的可达性。

## 启动本地 Web 应用

1. 如需在线地理编码、POI 搜索或路径规划，将根目录的 [.env.example](.env.example) 复制为 `.env`，填写天地图服务端 `TIANDITU_API_KEY`。高德 Web 服务 `AMAP_API_KEY` 用于备用路径规划，可留空。密钥仅供后端使用，请勿使用 `VITE_` 前缀或提交 `.env`。
2. 需要进行城市计算时，先按下方说明放置数据，再启动后端。

```powershell
.\.venv\Scripts\python.exe projects/WebGIS/app.py
```

3. 在另一个终端安装依赖并启动前端。只运行 Web 版时可跳过 Electron 二进制下载。

```powershell
$env:ELECTRON_SKIP_BINARY_DOWNLOAD = "1"
npm ci
npm run dev
```

打开 [本地界面](http://localhost:5173)，选择已安装数据的城市、出行方式与时间预算，运行可达性计算。[健康检查](http://127.0.0.1:5000/api/health) 返回 `status=running` 表示服务已启动。缺少数据时，预热日志会提示未找到文件，城市计算和部分地图功能不可用。

## 城市数据与信令验证

以下为南京示例布局，路径相对于 `projects/WebGIS/`。请使用有权使用的数据，保留 Shapefile 配套文件，并确保坐标参考系信息完整。

| 相对目录 | 文件与用途 |
| --- | --- |
| `Network/Nanjing/` | `NanjingRoad_foot.graphml`、`NanjingRoad_bike.graphml`、`NanjingRoad_car.graphml` 分别用于步行、骑行和驾车 |
| `Network/Nanjing/` | `Nanjing_NoRiver.shp` 及配套文件、`Nanjing_population.tif`、`Nan_GDP_2020.tif` 对应边界、人口和 GDP |
| `Network/Nanjing/` | `nanjing_bus.geojson`、`nanjing_metro.geojson` 用于公共交通 |
| `POI/Nanjing/` | 分类点数据，如 `南京市_shopping.geojson`、`南京市_education.geojson`，类别字段可用 `类别` 或 `category` |

北京、上海、武汉等城市的文件名见 [transport_modes.py](projects/WebGIS/transport_modes.py) 的 `get_city_data_config`。POI 命名匹配规则见 [Data_loader.py](projects/WebGIS/Data_loader.py)。

如有获准使用的南京信令数据，可另行运行居住地到工作地途中活动的留出验证。脚本按行解析 `POI/Nanjing/Users_signaling.geojson`，预处理格式和字段顺序须与 [load_trips](projects/WebGIS/ppa_signaling_validation.py) 一致。准备好路网、POI 和信令数据后执行

```powershell
.\.venv\Scripts\python.exe projects/WebGIS/ppa_signaling_validation.py
```

汇总结果位于 `POI/Nanjing/ppa_validation_results_route_sample_union/ppa_validation_summary.json`。脚本会保存断点，切换输入数据前请移走旧结果目录。信令、逐人记录和验证明细仅在本地处理，请勿上传。

## 测试与构建

```powershell
Push-Location projects/WebGIS
..\..\.venv\Scripts\python.exe -m unittest discover -s tests
Pop-Location
npm test
npm run build
```

后端测试覆盖双锚点可达性、交通参数和碳排放计算。前端测试覆盖中英文切换和地图标注。Web 构建产物位于 `dist/`。

## 目录

| 路径 | 内容 |
| --- | --- |
| `src/`、`public/` | Vue 界面、地图组件、静态资源 |
| `projects/WebGIS/` | Flask 入口、路网计算、G2SFCA、空间公平性、碳预算与出行推荐 |
| `projects/WebGIS/tests/`、`tests/` | Python 和前端回归测试 |
| `electron/` | 可选桌面入口。Windows 打包需要单独准备 `envs/projects/` 中的 Python 运行环境，城市数据另行配置 |
| `docs/` | 算法说明 |

## 许可

项目代码采用 [MIT License](LICENSE)。外部数据、地图服务和第三方依赖各自适用其原有许可或服务条款。
