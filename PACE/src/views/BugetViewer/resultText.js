import { pinyin } from 'pinyin-pro'

// Legacy analysis responses contain Chinese messages and taxonomy labels alongside numeric results.
const responseLabels = {
  "上次计算任务已结束或超时，可重新计算": "The previous calculation ended or timed out. You can run it again.",
  "人口栅格文件不存在: {file}": "Population raster not found: {file}",
  "无法加载行政边界数据": "Could not load administrative boundaries.",
  "获取区域边界失败: {detail}": "Could not retrieve the district boundary: {detail}",
  "获取路网失败: {detail}": "Could not retrieve the transport network: {detail}",
  "获取南京行政边界失败: {detail}": "Could not retrieve the Nanjing boundary: {detail}",
  "没有有效的居住地点数据": "No valid residential locations are available.",
  "未能从数据中提取有效的居住地点坐标": "No valid home coordinates were found.",
  "获取居住地点数据失败: {detail}": "Could not retrieve residential locations: {detail}",
  "检查数据状态时发生错误": "Could not check data availability.",
  "生成热力图图像失败": "Could not generate the heatmap.",
  "format 仅支持 png 或 shp": "Choose PNG or SHP for export.",
  "导出热力图失败: {detail}": "Could not export the heatmap: {detail}",
  "请提供查询参数 q": "Enter a search query.",
  "请提供位置坐标 lat / lng": "Provide a latitude and longitude.",
  "请提供出发地坐标 origin.lat / origin.lng": "Provide the origin coordinates.",
  "请提供目标位置坐标 target.lat / target.lng": "Provide the destination coordinates.",
  "请提供当前位置 lat / lng": "Provide the current location coordinates.",
  "请输入活动类型关键词": "Enter an activity keyword.",
  "请提供 lat 和 lng 参数": "Provide latitude and longitude.",
  "不支持的城市: {city}": "Unsupported city: {city}",
  "GWR {layer}栅格未生成。请确认该城市 GDP 与人口栅格可用并重新分析。": "The GWR {layer} raster is missing. Verify the city’s GDP and population rasters and rerun the analysis.",
  "边界数据中找不到区域名称字段": "District names are missing from the boundary data.",
  "未找到区域: {district}": "District not found: {district}",
  "未找到南京行政边界文件": "Nanjing boundary file not found.",
  "热力图图片数据为空": "The heatmap image is empty.",
  "不支持的图层: {layer}": "Unsupported layer: {layer}",
  "正在进行 LISA 置换检验（{i}/{n}）...": "Running the LISA permutation test ({i}/{n})…",
  "未找到城市{layer}栅格: {city}": "No {layer} raster found for {city}.",
  "传入 accessibility_raster 时必须同时提供 bounds=(min_lon, min_lat, max_lon, max_lat)": "The accessibility raster requires geographic bounds.",
  "未找到 POI 文件: {file}": "Place data file not found: {file}",
  "加载 POI 文件失败: {file}": "Could not load place data: {file}",
  "已按路线预览顺序（活动以预览中上一站为基准）为您规划 {n} 条串联 {places} 的最优出行路线": "Planned {n} itineraries linking {places} in the previewed stop order.",
  "已按选定活动地点规划串联出行路线：{places}": "Planned an itinerary linking the selected locations: {places}",
  "已按路线预览顺序为您推荐 {n} 个「{query}」相关目的地": "Found {n} destinations matching “{query}” in the previewed route order.",
  "在{place}附近未找到足够分散的 {n} 个活动地点，请换关键词": "Could not find {n} sufficiently separated locations near {place}. Try another keyword.",
  "工作位置": "Work location",
  "未找到 {district} 分区缓存，正在计算全市可达性后提取…": "No cached result for {district}. Calculating accessibility across the city…",
  "无可达性数据": "No accessibility data",
  "可达性(2SFCA) {type} ({i}/{n})": "2SFCA accessibility: {type} ({i}/{n})",
  "{from} → {to} 路线规划失败": "Could not plan a route from {from} to {to}.",
  "地铁接驳分析完成：可接驳 {yes} 格，不可接驳 {no} 格（阈值 {m}m）": "Subway access checked: {yes} cells within {m} m, {no} outside.",
  "计算 {type}（{mode}，{time}min，d0≈{distance}m）": "Calculating {type} ({mode}, {time} min, d0 ≈ {distance} m)",
  "等待服务器响应": "Waiting for the server",
  "进度查询失败": "Could not retrieve progress",
  "人口": "Population",
  "人均GDP": "Per capita GDP",
  "人口密度": "Population density",
  "居住点": "Home location",
  "工作地": "Workplace",
  "步行接驳": "Walking connection",
  "{n} 分钟": "{n} min",
  "时间未知": "Time unknown",
  "人口加权": "Population weighted",
  "活动空间 {n}：{route}": "Activity space {n}: {route}",
  "{route}（仅通勤路线）": "{route} (commute route only)",
  "{route}（无可行活动空间）": "{route} (no feasible activity space)",
  "无剩余弹性时间": "No flexible time remaining",
  "未找到匹配地址（已尝试天地图 + 本地POI搜索）": "No address found in Tianditu or the local place database.",
  "搜索失败（请确认后端已启动）": "Search failed. Check that the server is running.",
  "搜索失败": "Search failed",
  "娱乐": "Recreation",
  "{place}（待选点）": "{place} (pending pick)",
  "{place}（待推荐）": "{place} (pending recommendation)",
  "南京": "Nanjing",
  "武汉": "Wuhan",
  "北京": "Beijing",
  "上海": "Shanghai",
  "六合区": "Luhe District",
  "用户{id} 居住地": "Home of user {id}",
  "用户{id} 工作地": "Workplace of user {id}",
  "活动{n}": "Activity {n}",
  "活动": "Activity",
  "居住位置": "Home",
  "驾车": "Driving",
  "开车": "Driving",
  "公交车": "Bus",
  "地铁": "Subway",
  "私家车": "Private car",
  "极致低碳": "Lowest emissions",
  "常规出行": "Standard travel",
  "绿色出行": "Green travel",
  "最快到达": "Fastest arrival",
  "组合交通": "Multimodal travel",
  "低碳优先": "Low-carbon priority",
  "方案 {plan} 活动": "Plan {plan} activity",
  "该位置公共服务配套完善，各项设施可达性均处于全市领先水平。": "This location ranks among the best in the city for access to public services.",
  "该位置生活配套较为齐全，多数设施可达性高于全市平均水平。": "Most facilities at this location are more accessible than the city average.",
  "该位置生活配套水平一般，部分设施可达性有待提升。": "Access to local services is average. Some facilities could be made easier to reach.",
  "该位置公共服务覆盖不足，多数设施可达性低于全市平均水平。": "Public service coverage is limited. Access to most facilities is below the city average.",
  "优势资源：{types}方面表现突出，在全市排名靠前。": "Local strengths include {types}, which rank highly citywide.",
  "改善方向：{types}方面相对薄弱，建议关注相关配套建设规划。": "Access to {types} is relatively poor. Check plans for new facilities.",
  "综合公平性评分 {score} 分，整体居住品质良好。": "The overall equity score is {score}, indicating good residential conditions.",
  "综合公平性评分 {score} 分，建议结合个人出行能力综合判断。": "The overall equity score is {score}. Interpret this alongside individual mobility needs.",
  "优秀": "Excellent",
  "良好": "Good",
  "一般": "Fair",
  "待改善": "Needs improvement",
  "在可用时间内无法沿所选路网从起点到达终点": "The destination cannot be reached from the origin on the selected network within the available time.",
  "当前路网与时间预算下没有可行活动空间": "No activity space is feasible on this network within the time budget.",
  "活动停留时间超过可用总时长": "The activity duration exceeds the available time.",
  "缺少该交通方式的路网，无法计算网络活动空间": "Network data are unavailable for this mode. Its activity space cannot be calculated.",
  "起终点步行接入路网所需时间超过出行预算": "Walking to and from the network exceeds the travel time budget.",
  "缺少停车后接驳的步行路网": "The walking network needed after parking is unavailable.",
  "预算内没有可停车并回到同一停车点取车的公共停车设施": "No public parking site allows time to park, visit the activity and return to the car.",
  "预算内没有可停车并完成后续行程的公共停车设施": "No public parking site allows enough time to park and complete the onward trip.",
  "请至少选择一种想去的 POI 类型": "Select at least one place type.",
  "请至少添加2个活动以计算活动间隙的可达范围": "Add at least two activities to calculate accessibility between them.",
  "当前活动安排无空闲时段（请确保活动之间有间隔）": "There are no free intervals in this schedule. Leave a gap between activities.",
  "活动之间没有空闲时段，无法计算可达范围。": "There is no time between activities to calculate a reachable area.",
  "到访时段应按 POI 类别设置": "Set visit windows separately for each place type.",
  "到访时段需要不同的起止时刻，取值为当日 0 至 1440 分钟": "Enter distinct start and end times between 0 and 1440 minutes.",
  "请至少提供2个活动（含开始时间和结束时间）": "Provide at least two activities with start and end times.",
  "活动「{name}」缺少坐标，请完成地址搜索": "Choose a location for {name} using address search.",
  "活动「{name}」缺少开始或结束时间": "Enter start and end times for {name}.",
  "网络请求失败: {detail}": "Network request failed: {detail}",
  "请求失败 {code}": "Request failed ({code})",
  "HTTP错误! 状态码: {code}": "HTTP error {code}",
  "分析失败: {detail}": "Analysis failed: {detail}",
  "计算失败: {detail}": "Calculation failed: {detail}",
  "获取结果失败": "Could not retrieve the result",
  "低-低聚集 (LL)": "Low–low cluster (LL)",
  "低-高聚集 (LH)": "Low–high cluster (LH)",
  "高-低聚集 (HL)": "High–low cluster (HL)",
  "高-高聚集 (HH)": "High–high cluster (HH)",
  "低-高离群 (LH)": "Low–high outlier (LH)",
  "高-低离群 (HL)": "High–low outlier (HL)",
  "GWR · 人均 GDP 系数 β₁": "GWR · Per capita GDP coefficient β₁",
  "GWR · 人口密度系数 β₂": "GWR · Population density coefficient β₂",
  "LISA 聚类分析": "LISA cluster analysis",
  "LISA 显著性（P 值）": "LISA significance (p-value)",
  "该栅格无有效 GWR β₁ 系数": "No valid GWR β₁ coefficient in this cell",
  "该栅格无有效 GWR β₂ 系数": "No valid GWR β₂ coefficient in this cell",
  "局部系数": "Local coefficient",
  "Y=可达性；X₁=人均GDP（log）": "Y = accessibility, X₁ = log per capita GDP",
  "Y=可达性；X₂=人口密度（log，人/km²）": "Y = accessibility, X₂ = log population density (people/km²)",
  "该栅格无有效 P 值": "No valid p-value in this cell",
  "（多为无效可达性像元）": "(Usually a cell with missing accessibility data)",
  "显著 (p &lt; 0.05)": "Significant (p &lt; 0.05)",
  "不显著 (p ≥ 0.05)": "Not significant (p ≥ 0.05)",
  "LISA 显著性 · 像元信息": "LISA significance · Cell details",
  "P 值（双侧）": "Two-sided p-value",
  "检验结论": "Test result",
  "观测局部 Moran": "Observed local Moran",
  "该栅格无有效莫兰指数": "No valid Moran index in this cell",
  "空间公平性 · 像元信息": "Spatial equity · Cell details",
  "局部莫兰指数": "Local Moran index",
  "值": "value",
  "LISA 类别": "LISA class",
  "等待计算": "Waiting to calculate",
  "正在准备数据": "Preparing data",
  "正在加载网络数据": "Loading the transport network",
  "正在加载POI数据": "Loading places",
  "正在初始化计算器": "Initializing the calculator",
  "POI 数据加载失败": "Could not load place data",
  "正在处理结果": "Processing results",
  "高分辨率计算完成，耗时 {s} 秒": "High-resolution calculation completed in {s} seconds",
  "已选择POI类型: {type}，子类别: {sub}（{n}个POI）": "Selected place type: {type}, subcategory: {sub} ({n} places)",
  "已选择POI类型: {type}": "Selected place type: {type}",
  "使用缓存的 {type} 可达性结果（{city}）": "Using cached accessibility results for {type} in {city}",
  "使用已缓存的可达性结果（{city}，POI类型: {type}）": "Using cached accessibility results for {city}, place type: {type}",
  "已有计算任务在运行，请等待完成后再试": "A calculation is already running. Wait for it to finish.",
  "高分辨率可达性计算已开始，请通过 /api/get_progress 端点查询进度": "High-resolution accessibility calculation started. Progress is available at /api/get_progress.",
  "启动计算时发生错误": "Could not start the calculation.",
  "请先运行可达性计算": "Run the accessibility calculation first.",
  "计算结果无效（transform为None），请重新计算": "The result has no coordinate transform. Run the calculation again.",
  "生成可视化图像失败": "Could not generate the visualization.",
  "已有公平性分析任务在运行，请等待完成后再试": "An equity analysis is already running. Wait for it to finish.",
  "正在启动公平性分析...": "Starting equity analysis…",
  "公平性分析已开始，请通过进度接口查询状态": "Equity analysis started.",
  "暂无公平性分析结果，请先运行分析": "Run the equity analysis to obtain results.",
  "公平性分析仍在进行中": "Equity analysis is still running.",
  "请先运行公平性分析": "Run the equity analysis first.",
  "公平性栅格数据不完整，请重新分析": "The equity raster is incomplete. Run the analysis again.",
  "显著性 P 值栅格未生成，请重新运行公平性分析": "The p-value raster is unavailable. Run the equity analysis again.",
  "分析失败": "Analysis failed",
  "分析完成": "Analysis complete",
  "分析完成（使用缓存可达性栅格）": "Analysis complete (cached accessibility raster)",
  "正在准备公平性分析...": "Preparing equity analysis…",
  "已使用缓存可达性栅格": "Using the cached accessibility raster",
  "可达性栅格计算完成": "Accessibility raster calculated",
  "正在由 POI 生成可达性栅格...": "Generating an accessibility raster from places…",
  "可达性栅格准备完成": "Accessibility raster ready",
  "正在计算局部 Moran 指数...": "Calculating local Moran’s I…",
  "正在生成 LISA 聚类与公平性指标...": "Generating LISA clusters and equity metrics…",
  "正在整理分析结果...": "Preparing analysis results…",
  "正在计算 GWR 局部系数 ({i}/{n})...": "Calculating local GWR coefficients ({i}/{n})…",
  "人口栅格对齐失败": "Could not align the population raster.",
  "有效像元不足": "Too few valid cells.",
  "GWR 系数估计失败（有效系数过少）": "Too few valid coefficients for GWR estimation.",
  "可达性栅格计算失败": "Could not calculate the accessibility raster.",
  "可达性栅格为空": "The accessibility raster is empty.",
  "可达性栅格尺寸无效": "Invalid accessibility raster dimensions.",
  "可达性栅格无有效值": "The accessibility raster has no valid values.",
  "未找到城市人口栅格: {city}": "No population raster found for {city}.",
  "GWR 有效像元不足 ({n} < {min})": "Too few valid GWR cells ({n} < {min}).",
  "正在生成需求网格": "Generating the demand grid",
  "正在提取人口数据": "Extracting population data",
  "无有效人口数据": "No valid population data",
  "未找到可用POI，正在返回空结果": "No places found. Returning an empty result.",
  "正在计算 {activity} 可达性（多交通方式加权）": "Calculating mode-weighted accessibility for {activity}",
  "正在回填栅格结果": "Writing raster results",
  "正在加载城市数据": "Loading city data",
  "正在初始化碳预算计算器": "Initializing the carbon budget calculation",
  "碳预算热力图计算完成": "Carbon budget heatmap complete",
  "正在生成网格...": "Generating the grid…",
  "正在提取人口数据...": "Extracting population data…",
  "已使用 {district} 分区可达性缓存": "Using cached accessibility for {district}",
  "已从全市结果提取 {district} 分区可达性": "Extracted accessibility for {district} from the citywide result",
  "正在计算最低碳预算标准…": "Calculating the minimum carbon budget…",
  "正在计算碳预算分配（λ / A_i，上限为等额人均的 3 倍）...": "Allocating carbon budgets (λ / A_i, capped at three times the equal per-person share)…",
  "正在回填栅格...": "Writing raster values…",
  "正在计算统计信息...": "Calculating statistics…",
  "最低碳预算缓存命中 ({n} 格点)": "Using cached minimum carbon budgets ({n} cells)",
  "正在批量检索直线最近 POI…": "Finding the nearest places by straight-line distance…",
  "最低碳预算 {done}/{n}": "Minimum carbon budget: {done}/{n}",
  "碳预算热力图计算已开始 (区域: {district})": "Carbon budget heatmap started for {district}",
  "启动碳预算计算时发生错误": "Could not start the carbon budget calculation.",
  "碳预算栅格已就绪": "Carbon budget raster ready",
  "碳预算尚未就绪，请稍后在碳预算分析中运行计算": "Run the carbon budget analysis to prepare the raster.",
  "请先运行碳预算计算": "Run the carbon budget calculation first.",
  "获取碳预算热力图结果失败": "Could not retrieve the carbon budget heatmap.",
  "坐标变换信息缺失": "Coordinate transform unavailable",
  "暂无 {mode} 图层数据，请先完成碳预算计算": "Complete the carbon budget calculation to view the {mode} layer.",
  "地理编码请求失败": "Location search failed.",
  "附近未找到「{query}」相关地点，请换关键词": "No nearby places match “{query}”. Try another search term.",
  "至少需要两个已确认的活动地点": "At least two confirmed activity locations are required.",
  "请提供至少两个已确认的活动地点": "Provide at least two confirmed activity locations.",
  "请至少提供两个已确认的活动地点": "Provide at least two confirmed activity locations.",
  "请提供至少两个带坐标的站点": "Provide at least two stops with coordinates.",
  "无法规划活动间出行路线，请检查地点坐标": "Could not plan a route between activities. Check their coordinates.",
  "该优化方案暂时无法规划路线，请换其他方式或调整站点顺序": "No route is available for this plan. Try another mode or change the stop order.",
  "该出行方式暂无法规划路线，请换其他方式或调整站点顺序": "No route is available for this mode. Try another mode or change the stop order.",
  "未配置天地图或高德路径规划 Key": "No Tianditu or Amap routing key is configured.",
  "未知出行方案: {id}": "Unknown travel plan: {id}",
  "请输入活动类型关键词，如：咖啡、公园、超市": "Enter an activity keyword, such as coffee, park or supermarket.",
  "请至少为第一个活动选择地点，作为 POI 推荐起点": "Choose a location for the first activity to start the place search.",
  "出行链至少需要两个站点": "An itinerary requires at least two stops.",
  "出行链路线规划失败": "Could not plan the itinerary.",
  "多活动推荐至少需要两个活动类型": "Select at least two activity types for this recommendation.",
  "未找到可串联的 POI 组合，请换关键词": "No matching places could be linked. Try different keywords.",
  "未能生成有效的多活动串联路线，请调整活动类型": "Could not generate an itinerary. Adjust the activity types.",
  "在{scope}未找到「{query}」相关 POI，请换关键词": "No places matching “{query}” were found in {scope}. Try another keyword.",
  "在{place}附近未找到匹配的 POI，请换关键词": "No matching places were found near {place}. Try another keyword.",
  "未能规划到「{place}」相关目的地的出行路线，请换地点后重试": "No route to a destination matching “{place}” was found. Try another location.",
  "请至少选择两个活动地点以规划出行路线（居住点仅用于碳预算，不参与路线）": "Choose at least two activity locations for routing. Your home location is used for the carbon budget.",
  "时间预算须为非负有限数值": "Enter a finite, nonnegative time budget.",
  "停留时间须为非负有限数值": "Enter a finite, nonnegative stay duration.",
  "请至少为一项活动设置大于 0 的每周出行次数": "Set a positive weekly trip frequency for at least one activity.",
  "请至少选择一个位置（出发地）": "Select an origin.",
  "请至少选择一个出发地": "Select an origin.",
  "可达性计算引擎初始化失败，请确认路网与 POI 数据已加载": "Could not initialize accessibility calculations. Check that network and place data are loaded.",
  "潜在活动空间生成失败": "Could not generate the potential activity space.",
  "正在批量匹配最近地铁站…": "Finding the nearest subway stations…",
  "接驳距离判定完成": "Access distances checked",
  "地铁模式：正在分析 {n} 个格点接驳情况（批量）…": "Checking subway access for {n} cells…",
  "地铁可达性计算完成（无格点可接驳地铁站）": "Subway accessibility complete. No cells have access to a station.",
  "预计算 {n} 个地铁格点接驳站点…": "Finding subway access stations for {n} cells…",
  "预计算地铁格点接驳 {i}/{n}": "Computing station access for cells {i}/{n}",
  "预计算 {n} 个设施接驳站点…": "Finding access stations for {n} facilities…",
  "预计算设施接驳 {i}/{n}": "Computing facility access {i}/{n}",
  "正在计算设施服务比率（地铁线网）...": "Calculating facility service ratios on the subway network…",
  "地铁 Step1 设施服务比率 {i}/{n}": "Subway step 1: facility service ratios {i}/{n}",
  "地铁 Step2：计算 {n} 个需求点可达性…": "Subway step 2: calculating accessibility for {n} demand points…",
  "正在复核地铁步行接驳可达性…": "Checking walking connections to the subway…",
  "地铁接驳复核 {i}/{n}": "Checking subway access {i}/{n}",
  "地铁可达性计算完成": "Subway accessibility complete",
  "选择{mode}完成全部 {n} 项活动，相对减少 {pct}% 碳排放，为您节省 {kg} kg 碳预算！": "Choose {mode} to visit all {n} activities to reduce emissions by {pct}% and save {kg} kg of your carbon allowance.",
  "选择{mode}前往该地点，相对减少 {pct}% 碳排放，为您节省 {kg} kg 碳预算！": "Choose {mode} to reach this destination to reduce emissions by {pct}% and save {kg} kg of your carbon allowance.",
  "请先确认今日固定活动安排": "Confirm today’s fixed activity schedule first.",
  "请至少填写一条完整出行信息": "Enter at least one complete trip.",
  "居住位置坐标无效": "The home coordinates are invalid.",
  "活动 {n} 缺少地点坐标": "Activity {n} has no coordinates.",
  "出行 {n} 缺少地点坐标": "Trip {n} has no coordinates.",
  "专卖店": "Specialty stores",
  "专科医院": "Specialist hospitals",
  "个人用品/化妆品店": "Personal care and cosmetics stores",
  "中餐厅": "Chinese restaurants",
  "交通服务相关": "Transport services",
  "休闲场所": "Leisure venues",
  "传媒机构": "Media organizations",
  "住宿服务相关": "Accommodation services",
  "体育休闲服务场所": "Sports and leisure facilities",
  "体育用品店": "Sporting goods stores",
  "便民商店/便利店": "Convenience stores",
  "停车场": "Parking lots",
  "公交车站": "Bus stops",
  "公司": "Companies",
  "公司企业": "Businesses",
  "公园广场": "Parks and squares",
  "公检法机构": "Police, prosecution and court offices",
  "农林牧渔基地": "Agriculture, forestry and fishery sites",
  "冷饮店": "Cold drink shops",
  "医疗保健服务场所": "Health care facilities",
  "医药保健销售店": "Pharmacies and health stores",
  "咖啡厅": "Cafés",
  "商业贸易": "Trade and commerce",
  "商场": "Shopping centers",
  "地铁站": "Subway stations",
  "培训机构": "Training centers",
  "外国餐厅": "International restaurants",
  "娱乐场所": "Entertainment venues",
  "学校": "Schools",
  "家居建材市场": "Home improvement markets",
  "家电电子卖场": "Appliance and electronics stores",
  "工厂": "Factories",
  "度假疗养场所": "Resorts and retreats",
  "建设工程": "Construction firms",
  "快餐厅": "Fast food restaurants",
  "政府及社会团体相关": "Public and community organizations",
  "政府机关": "Government offices",
  "旅馆招待所": "Inns and guesthouses",
  "服装鞋帽皮具店": "Clothing, footwear and leather goods",
  "机械设备": "Machinery and equipment",
  "汽车维修": "Vehicle repair",
  "汽车销售": "Car dealerships",
  "电子电气": "Electrical and electronics businesses",
  "社会团体": "Community organizations",
  "科技公司": "Technology companies",
  "科教文化场所": "Science, education and cultural venues",
  "科研机构": "Research institutes",
  "糕饼店": "Bakeries",
  "综合公司": "General businesses",
  "综合医院": "General hospitals",
  "综合市场": "General markets",
  "自动提款机": "ATMs",
  "花鸟鱼虫市场": "Flower and pet markets",
  "茶艺馆": "Teahouses",
  "诊所": "Clinics",
  "购物相关场所": "Shopping venues",
  "超级市场": "Supermarkets",
  "运动场馆": "Sports venues",
  "金融保险服务机构": "Financial and insurance institutions",
  "银行": "Banks",
  "风景名胜": "Scenic attractions",
  "风景名胜相关": "Tourist attractions and services",
  "餐饮相关场所": "Food and drink venues"
}

const modeKeys = {
  foot: 'foot', walk: 'foot', bike: 'bike', metro: 'subway', subway: 'subway',
  bus: 'bus', drive: 'car', car: 'car', private_car: 'car'
}
const han = /\p{Script=Han}/u
const parameter = /\{(\w+)\}/g

function compileTemplate(source, target) {
  const names = []
  const fragments = source.split(parameter).map((part, i) => {
    if (i % 2 === 0) return part.replace(/[.*+?^$\{()|[\]\\}]/g, '\\$&')
    names.push(part)
    return ['n', 'i', 'pct', 'kg', 'score', 'plan'].includes(part) ? '([0-9.]+)' : '(.*?)'
  })
  return { regex: new RegExp('^' + fragments.join('') + '$', 'u'), names, target }
}

const placeCache = new Map()
export function romanizePlace(label) {
  if (placeCache.has(label)) return placeCache.get(label)
  const formatted = label.replace(/\p{Script=Han}+/gu, part => {
    const district = part.endsWith('区')
    const characters = district ? part.slice(0, -1) : part
    const syllables = pinyin(characters, { toneType: 'none', type: 'array' }).join('')
    return syllables.charAt(0).toUpperCase() + syllables.slice(1) + (district ? ' District' : '')
  })
  if (placeCache.size >= 2048) placeCache.clear()
  placeCache.set(label, formatted)
  return formatted
}

export function createDisplayFormatters(locale, t, messages) {
  const exact = { en: new Map(), zh: new Map() }
  const patterns = { en: [], zh: [] }
  function register(zh, en, allowTemplate) {
    if (!zh || !en || zh === en) return
    for (const [lang, source, target] of [['en', zh, en], ['zh', en, zh]]) {
      if (!source.includes('{')) exact[lang].set(source, target)
      else if (allowTemplate) patterns[lang].push(compileTemplate(source, target))
    }
  }
  for (const [zh, en] of Object.entries(responseLabels)) register(zh, en, true)
  for (const [key, zh] of Object.entries(messages.zh)) {
    const en = messages.en[key]
    // Templates with only placeholders or adjacent fields cannot identify a message reliably.
    register(zh, en, han.test(zh) && !zh.includes('}{') && /[A-Za-z]{2}/.test(en?.replace(parameter, '') || ''))
  }

  function text(value) {
    const raw = String(value ?? '')
    const lang = locale.value === 'en' ? 'en' : 'zh'
    const trimmed = raw.trim()
    if (exact[lang].has(trimmed)) return exact[lang].get(trimmed)
    if (!trimmed || (lang === 'en' ? !han.test(trimmed) : han.test(trimmed))) return raw
    const timedName = /^(\d{1,2}:\d{2}[-–]\d{1,2}:\d{2}\s+)(.+)$/.exec(trimmed)
    if (timedName) return timedName[1] + name(timedName[2])
    for (const { regex, names, target } of patterns[lang]) {
      const match = regex.exec(trimmed)
      if (match) {
        const fields = Object.fromEntries(names.map((key, i) => [key, match[i + 1]]))
        return target.replace(parameter, (_, key) => {
          const value = fields[key]
          return ['place', 'places', 'from', 'to', 'route', 'district', 'city', 'query', 'name'].includes(key)
            ? name(value) : text(value)
        })
      }
    }
    if (trimmed.includes(': ')) {
      const pos = trimmed.indexOf(': ')
      const title = trimmed.slice(0, pos)
      const detail = trimmed.slice(pos + 2)
      return `${text(title)}: ${text(detail)}`
    }
    const separator = /(、| → | · | \+ |, |，)/
    const parts = trimmed.split(separator)
    if (parts.length > 1) {
      return parts.map((part, i) => i % 2 === 0 ? text(part) : (['、', '，'].includes(part) && lang === 'en' ? ', ' : part)).join('')
    }
    return raw
  }

  function name(value, englishName) {
    const raw = String(value ?? '')
    const label = text(raw)
    if (locale.value !== 'en') return label
    if (englishName && !han.test(englishName)) return englishName
    if (!han.test(label)) return label
    return romanizePlace(label)
  }
  function mode(value) {
    return modeKeys[value] ? t(modeKeys[value]) : text(value)
  }
  return { text, place: name, mode }
}
