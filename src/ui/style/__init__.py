"""项目自己的界面层。

- :mod:`tokens` / :mod:`qss` / :mod:`fonts` 把 ok-script 的 Qt 外观改成 ok-bd2 的
  设计系统（配色、MiSans、字号阶梯、浅蓝横幅等），由 :mod:`install` 一次性装上。
- :mod:`widgets` 是照着 ok-bd2 网页端做的零件，写页面时直接用。

这里故意不在包初始化时导入 :mod:`install` 和 :mod:`widgets`：``src/config.py``
要能在 ok-script 启动早期只导入令牌，避免连带导入整套控件。
"""
