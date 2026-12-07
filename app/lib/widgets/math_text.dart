import 'package:flutter/material.dart';
import 'package:flutter_math_fork/flutter_math.dart';
import 'package:markdown/markdown.dart' as md;

import 'math_markdown.dart';

/// Read-only AI content. Models, editable text and submission payloads keep
/// their original strings. The parsed document belongs to this widget only.
class MathText extends StatefulWidget {
  const MathText(this.text, {super.key, this.style, this.selectable = false})
    : inlineOnly = false;
  const MathText.inline(this.text, {super.key, this.style})
    : inlineOnly = true,
      selectable = false;
  final String text;
  final TextStyle? style;
  final bool inlineOnly;
  // Opt in only on read-only surfaces, never intercept choice/card presses.
  final bool selectable;

  @override
  State<MathText> createState() => _MathTextState();
}

class _MathTextState extends State<MathText> {
  List<md.Node> _parse() =>
      parseMathMarkdown(widget.text, inlineOnly: widget.inlineOnly);
  late var nodes = _parse();

  @override
  void didUpdateWidget(MathText oldWidget) {
    super.didUpdateWidget(oldWidget);
    if (widget.text != oldWidget.text ||
        widget.inlineOnly != oldWidget.inlineOnly) {
      nodes = _parse();
    }
  }

  @override
  Widget build(BuildContext context) {
    final style = DefaultTextStyle.of(context).style.merge(widget.style);
    final content = _DocumentView(context).blocks(nodes, style);
    return widget.selectable && SelectionContainer.maybeOf(context) == null
        ? SelectionArea(child: content)
        : content;
  }
}

// Render data nodes, not HTML. Links have no actions; Markdown images only
// display alt text. Authenticated question assets use their existing widgets.
class _DocumentView {
  _DocumentView(this.context);
  final BuildContext context;

  Widget _stack(List<Widget> children) => children.length == 1
      ? children.single
      : Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          mainAxisSize: MainAxisSize.min,
          spacing: 6,
          children: children,
        );

  Widget blocks(List<md.Node> nodes, TextStyle style) =>
      _stack([for (final node in nodes) _block(node, style)]);

  Widget _block(md.Node node, TextStyle style) {
    if (node is! md.Element) return Text(node.textContent, style: style);
    final children = node.children ?? const <md.Node>[];
    switch (node.tag) {
      case displayMathTag:
        return _formula(node, style);
      case 'ul':
      case 'ol':
        final start = int.tryParse(node.attributes['start'] ?? '') ?? 1;
        return _stack([
          for (var i = 0; i < children.length; i++)
            Row(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text(node.tag == 'ul' ? '•  ' : '${start + i}. ', style: style),
                Expanded(child: _block(children[i], style)),
              ],
            ),
        ]);
      case 'table':
        final rows = [
          for (final group in children.whereType<md.Element>())
            ...?group.children?.whereType<md.Element>(),
        ];
        return Table(
          border: TableBorder.all(color: Theme.of(context).dividerColor),
          children: [
            for (final row in rows)
              TableRow(
                children: [
                  for (final cell in row.children ?? <md.Node>[])
                    Padding(
                      padding: const EdgeInsets.all(4),
                      child: _block(cell, style),
                    ),
                ],
              ),
          ],
        );
      case 'pre':
        return Text(
          node.textContent,
          style: style.copyWith(fontFamily: 'monospace'),
        );
      case 'hr':
        return const Divider();
      case 'th':
        style = style.copyWith(fontWeight: FontWeight.bold);
      case 'h1' || 'h2' || 'h3' || 'h4' || 'h5' || 'h6':
        final level = int.parse(node.tag[1]);
        style = style.copyWith(
          fontWeight: FontWeight.bold,
          fontSize: (style.fontSize ?? 14) * (1.65 - level * .09),
        );
    }
    final widgets = <Widget>[];
    final inline = <InlineSpan>[];
    void flush() {
      if (inline.isEmpty) return;
      widgets.add(Text.rich(TextSpan(children: List.of(inline)), style: style));
      inline.clear();
    }

    for (final child in children) {
      if (child is md.Element &&
          const {
            displayMathTag,
            'p',
            'ul',
            'ol',
            'pre',
            'blockquote',
            'table',
          }.contains(child.tag)) {
        flush();
        widgets.add(_block(child, style));
      } else {
        inline.add(_span(child, style));
      }
    }
    flush();
    return _stack(widgets);
  }

  InlineSpan _span(md.Node node, TextStyle style) {
    if (node is! md.Element) return TextSpan(text: node.textContent);
    switch (node.tag) {
      case inlineMathTag || displayMathTag:
        return WidgetSpan(
          // A horizontal viewport has no alphabetic baseline. Aligning its
          // bottom to the baseline would lift tall matrices above the prose.
          alignment: PlaceholderAlignment.middle,
          style: style,
          child: _formula(node, style, inline: true),
        );
      case 'br':
        return const TextSpan(text: '\n');
      case 'img':
        return TextSpan(text: node.attributes['alt'] ?? '');
      case 'strong':
        style = style.copyWith(fontWeight: FontWeight.bold);
      case 'em':
        style = style.copyWith(fontStyle: FontStyle.italic);
      case 'code':
        style = style.copyWith(fontFamily: 'monospace');
    }
    return TextSpan(
      style: style,
      children: [
        for (final child in node.children ?? <md.Node>[]) _span(child, style),
      ],
    );
  }

  Widget _formula(md.Element node, TextStyle style, {bool inline = false}) =>
      Formula(
        node.textContent,
        source: node.attributes['source'],
        style: style,
        inline: inline,
      );
}

/// Use directly only for fields whose contract **is** a formula.
class Formula extends StatelessWidget {
  const Formula(
    this.tex, {
    super.key,
    this.style,
    this.source,
    this.inline = false,
  });
  final String tex;
  final TextStyle? style;
  final String? source;
  final bool inline;

  static final _unsupported = RegExp(
    r'\\(?:href|url|includegraphics|html[A-Za-z]*|input|include|require|'
    r'usepackage|newcommand|renewcommand|def|gdef)\b',
  );

  @override
  Widget build(BuildContext context) {
    final raw = source ?? tex;
    final effective = DefaultTextStyle.of(context).style.merge(style);
    final size = effective.fontSize ?? 14;
    final fallback = Text(
      raw,
      style: effective,
      textScaler: inline ? TextScaler.noScaling : null,
    );
    if (tex.length > 4096 || _unsupported.hasMatch(tex)) return fallback;
    return Semantics(
      label: raw,
      excludeSemantics: true,
      child: SingleChildScrollView(
        primary: false,
        scrollDirection: Axis.horizontal,
        child: Math.tex(
          displayTex(tex),
          textStyle: effective,
          mathStyle: inline ? MathStyle.text : MathStyle.display,
          // WidgetSpan scales its child; standalone formulas scale themselves.
          textScaleFactor: inline
              ? 1
              : MediaQuery.textScalerOf(context).scale(size) / size,
          settings: const TexParserSettings(maxExpand: 256),
          onErrorFallback: (_) => fallback,
        ),
      ),
    );
  }
}
