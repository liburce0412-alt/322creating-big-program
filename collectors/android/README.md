# CampusAI · Android 客户端

适用于 Android 10 及以上，界面使用 Android System WebView。打开应用即可查看时间线、项目周报、热力图、成就与 AI 对话。手机从系统读取已解锁亮屏期间的前台应用，把每段的起止时间、应用名称和可用的页面标题同步到当前账号。1.2 版同步服务会在时间线和统计中隐藏未识别应用的亮屏占位及已识别的系统桌面，保留原始事件、用户修正和有明确项目的活动。

[查看 1.0 版 Android 客户端真机时间线](preview.png)

## 开始记录

1. 安装 `CampusAI-debug.apk`，确认同步服务地址后登录或注册。使用同一签名的旧版「珠光记录」可直接覆盖升级，包名仍为 `cn.campus.activity`。公网地址为 `https://campusai.campus3ai.xyz/pearl`，同一局域网也可填写服务电脑的内网地址，例如 `http://192.168.1.10:5000`。公网服务使用 HTTPS。服务地址支持根路径或 `/pearl`，末尾的 `/api` 和斜杠会自动去除。
2. 点顶栏「开始记录」。首次使用时在「记录设置」内打开系统的「应用使用权限」，允许「CampusAI」并返回开始。采集和查看共用这个账号。再次点顶栏「暂停记录」即可收尾。
3. 需要记录具体页面时，进入「更多 → 记录设置 → 应用页面标题」，选择应用并按系统提示开启「CampusAI · 应用标题」无障碍服务。记录器从这些应用的可见窗格或标题控件提取标题，跳过密码和可编辑控件。页面没有可识别标题时，系统提供的 Activity 名称仅在详情中显示。
4. 记录期间，每次回到客户端都会补采最近的活动，同步成功后时间线自动刷新。后台采集由系统安排，周期下限为 15 分钟，省电策略可能延后执行。在「记录设置」中可查看待同步条数，或点「立即采集并同步」。暂停后已入队的数据继续等待同步。

登录或注册后，查看和后台同步共用同一个客户端会话，由服务端续期。退出会暂停记录，清除本机登录凭证并尝试注销服务端会话。断网也能退出，此时服务端会话会在到期后失效。未同步记录和已选的标题应用保留在原服务地址和账号下，重新登录同一账号后可继续同步。

每个片段使用独立 ID。客户端每次最多上传 50 条，收到整批已接收或已存在的确认后才清理这一批，随后继续上传余下的记录。锁屏、熄屏和设备重启都会切断活动。分屏使用时，片段归属最近恢复的 Activity。采集器最多回看最近 48 小时，Android 保留的系统事件也会随时间过期。[Android 系统使用事件](https://developer.android.com/reference/android/app/usage/UsageStatsManager#queryEvents(long,%20long))

## 项目、补记与纠正

在「项目」页可以按用途或项目查看当天用时。在「待归类」里点学习通，选择「应用默认」可把未指定项目的片段归到「课程学习」。需要区分具体课程时，可在「归类规则」里新增标题规则，例如把包含「操作系统」的页面归到这门课。也可以选择「只改一段」。

线下活动可补记起止时间、分类、描述和项目。手工记录页与时间线共用编辑器，支持修改和删除，删除前会要求确认。自动记录的标题或项目有误时，可以在详情里单独纠正，之后也可恢复原始值。归类、补记和纠正需要连接同步服务。

## 构建与验证

工程使用 JDK 17 及以上、Gradle 9.5.1、Android Gradle Plugin 9.2.1 和 Android SDK 36。从仓库根目录执行以下命令，生成的调试包位于 `collectors/android/build/outputs/apk/debug/`。

```sh
gradle -p collectors/android assembleDebug testDebugUnitTest
```

Android 构建会将仓库的 `frontend/` 资源一起写入 APK。改动时间线 JSX 后，先在 `frontend/` 执行 `npm ci` 和 `npm run build`。Windows 如需使用 D 盘英文路径，可把 Android 工程源码和生成目录放在同一盘，在该工程传 `-PclientWebDir=<仓库的 frontend 绝对路径>`。独立构建目录下的 APK 位于 `outputs/apk/debug/`。

```powershell
$env:ANDROID_USER_HOME = Join-Path (Resolve-Path 'collectors/android') '.android-local'
gradle -p collectors/android assembleDebug testDebugUnitTest
```

本机交付的 APK 使用该工程的独立调试签名。保留已忽略的 `.android-local/` 目录可继续覆盖安装本机后续调试版本。

测试在 Android 15 的 Robolectric 环境中使用模拟应用、测试账号和回环 HTTP 服务，覆盖应用切换、锁屏、重启、可选标题、账号隔离、客户端资源、离线退出、前台补采与多批重试。首次运行测试需要取得对应的测试运行时。
