import 'package:markdown/markdown.dart' as md;

const inlineMathTag = 'inline-math';
const displayMathTag = 'display-math';

final _markup = RegExp(
  r'[$`*_]|\\(?:\(|\[)|\]\(|^\s{0,3}(?:#{1,6} |[-+>] |\d+[.)] |~{3}|\|)|\|.*\n',
  multiLine: true,
);

List<md.Node> parseMathMarkdown(String source, {bool inlineOnly = false}) {
  if (source.length > 32768 || !_markup.hasMatch(source)) {
    return [md.Text(source)];
  }
  // GFM splits table cells *before* running inline syntaxes. Protect a TeX
  // pipe (absolute value, conditional probability) until that split is over.
  var pipe = '\uE000';
  while (source.contains(pipe)) {
    pipe += pipe;
  }
  final document = md.Document(
    encodeHtml: false,
    extensionSet: md.ExtensionSet.none,
    blockSyntaxes: [
      const md.FencedCodeBlockSyntax(),
      const _DisplayBlock(),
      _MathTable(pipe),
    ],
    inlineSyntaxes: [_MathSyntax(pipe: pipe)],
  );
  return inlineOnly
      ? [md.Element('p', document.parseInline(source))]
      : document.parse(source);
}

class _MathTable extends md.TableSyntax {
  const _MathTable(this.pipe);
  final String pipe;

  @override
  bool canParse(md.BlockParser parser) =>
      super.canParse(parser) &&
      '|'.allMatches(parser.next!.content).length <= 32;

  @override
  md.Node? parse(md.BlockParser parser) {
    final lines = [parser.current, parser.next!];
    parser.advance();
    parser.advance();
    while (!parser.isDone && !md.BlockSyntax.isAtBlockEnd(parser)) {
      lines.add(parser.current);
      parser.advance();
    }
    final prepared = [
      for (final line in lines) md.Line(_protect(line.content)),
    ];
    final result = super.parse(md.BlockParser(prepared, parser.document));
    if (result == null) parser.retreatBy(lines.length); // Not a GFM table.
    return result;
  }

  String _protect(String row) {
    if (!row.contains('|') || !(row.contains(r'$') || row.contains('\\'))) {
      return row;
    }
    final out = StringBuffer();
    var last = 0;
    md.Document(
      encodeHtml: false,
      extensionSet: md.ExtensionSet.none,
      inlineSyntaxes: [
        _MathSyntax(
          onFormula: (start, end) {
            out.write(row.substring(last, start));
            out.write(row.substring(start, end).replaceAll('|', pipe));
            last = end;
          },
        ),
      ],
    ).parseInline(row);
    return (out..write(row.substring(last))).toString();
  }
}

md.Element _formula(String raw, String tex, {required bool display}) =>
    md.Element.text(display ? displayMathTag : inlineMathTag, tex)
      ..attributes['source'] = raw;

class _DisplayBlock extends md.BlockSyntax {
  const _DisplayBlock();
  static final _opening = RegExp(r'^ {0,3}(\$\$|\\\[)[ \t]*$');
  static final _fence = RegExp(r'^ {0,3}(?:`{3,}|~{3,})');
  @override
  RegExp get pattern => _opening;

  // Only claim a block with a matching closing line. A truncated AI response
  // must not consume the next paragraph, code fence or valid formula.
  @override
  bool canParse(md.BlockParser parser) {
    final opening = pattern.firstMatch(parser.current.content)?[1];
    if (opening == null) return false;
    final close = opening == r'$$' ? opening : r'\]';
    for (var i = 1; ; i++) {
      final line = parser.peek(i)?.content;
      if (line == null || _fence.hasMatch(line)) return false;
      if (line.trim() == close) return true;
      if (_opening.hasMatch(line) || line.contains(close)) return false;
    }
  }

  @override
  md.Node parse(md.BlockParser parser) {
    final first = parser.current.content;
    final close = first.trim() == r'$$' ? r'$$' : r'\]';
    final lines = <String>[];
    parser.advance();
    while (parser.current.content.trim() != close) {
      lines.add(parser.current.content);
      parser.advance();
    }
    final raw = [first, ...lines, parser.current.content].join('\n');
    parser.advance();
    return _formula(raw, lines.join('\n'), display: true);
  }
}

class _MathSyntax extends md.InlineSyntax {
  _MathSyntax({this.pipe, this.onFormula}) : super(r'\$\$?|\\(?:\(|\[)');
  final String? pipe;
  final void Function(int, int)? onFormula;

  @override
  bool onMatch(md.InlineParser parser, Match match) {
    final open = match[0]!;
    final close = switch (open) {
      r'\(' => r'\)',
      r'\[' => r'\]',
      _ => open,
    };
    final display = open == r'$$' || open == r'\[';
    final s = parser.source;
    var i = match.end;
    if (open != r'$' || (i < s.length && !_space(s, i))) {
      while (i < s.length) {
        if (s.startsWith(close, i)) {
          // Don't pair prices ("$5 and $10") or use half of a block marker.
          if (open == r'$' &&
              (_space(s, i - 1) ||
                  s.startsWith(r'$$', i) ||
                  _digit(s, i + 1))) {
            break;
          }
          final end = i + close.length;
          if (i > match.end) {
            onFormula?.call(match.start, end);
            final raw = s.substring(match.start, end);
            final source = pipe == null ? raw : raw.replaceAll(pipe!, '|');
            parser.addNode(
              _formula(
                source,
                source.substring(open.length, source.length - close.length),
                display: display,
              ),
            );
            parser.consume(end - match.start);
            return false;
          }
          break;
        }
        if (s[i] == '`' ||
            (!display && s[i] == '\n') ||
            (open != close && s.startsWith(open, i))) {
          break;
        }
        // Escaped dollars and even backslash runs aren't closing delimiters.
        i += s[i] == '\\' ? 2 : 1;
      }
    }
    parser.addNode(md.Text(open));
    return true;
  }

  static bool _space(String s, int i) => s[i].trim().isEmpty;
  static bool _digit(String s, int i) =>
      i < s.length && s.codeUnitAt(i) >= 48 && s.codeUnitAt(i) <= 57;
}

final _slashes = RegExp(r'\\+');
final _legacyCommand = RegExp(
  r'(?:[dt]?frac|sqrt|sum|prod|lim|int|infty|sin|cos|tan|log|ln|left|right|'
  r'alpha|beta|theta|pi|vec|cdot|times|pm|leq?|geq?|neq)(?![A-Za-z])',
);

/// A legacy writer sometimes escaped *every* command one extra time. Only
/// disambiguate an isolated expression when every slash run fits that shape.
/// In particular, never unescape matrix/cases/aligned row separators.
String displayTex(String tex) {
  if (!tex.contains(r'\\') || tex.contains('\n')) return tex;
  for (final m in _slashes.allMatches(tex)) {
    if (m[0] != r'\\' || _legacyCommand.matchAsPrefix(tex, m.end) == null) {
      return tex;
    }
  }
  return tex.replaceAll(r'\\', '\\');
}
