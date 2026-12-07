import 'dart:async';

import 'package:flutter/material.dart';

import '../../theme/app_theme.dart';
import '../../theme/b3_layout.dart';
import '../../theme/b3_components.dart';

import '../../api/api_failure.dart';
import '../../api/textbook_api.dart';
import '../../data/attachment_service.dart';
import '../../data/api_study_repository.dart';
import '../../data/study_repository.dart';
import '../../models/study.dart';
import '../../models/submission.dart';
import 'learning_widgets.dart';
import 'record_pages.dart';
import 'submission_controller.dart';
import 'pdf_attachment_flow.dart';
import '../../navigation/app_overlays.dart';

class SubmissionForm extends StatefulWidget {
  const SubmissionForm({
    super.key,
    required this.repository,
    required this.session,
    this.attachmentService,
    this.sharedPdf,
  });
  final StudyRepository repository;
  final StudySession session;
  final AttachmentService? attachmentService;
  final StudyAttachment? sharedPdf;
  @override
  State<SubmissionForm> createState() => _SubmissionFormState();
}

class _SubmissionFormState extends State<SubmissionForm> {
  final _form = GlobalKey<FormState>();
  final _title = TextEditingController();
  final _files = <StudyAttachment>[];
  late StudyAttachment? _pendingSharedPdf = widget.sharedPdf;
  OutputType _type = OutputType.concept;
  bool _saving = false,
      _picking = false,
      _allowPop = false,
      _confirming = false;
  String? _error;
  late final _attachments =
      widget.attachmentService ?? AttachmentService(allowSourcePdf: true);
  late final _submission = SubmissionController(widget.repository);

  @override
  void initState() {
    super.initState();
    _submission.addListener(_update);
    if (_pendingSharedPdf != null) {
      _picking = true;
      WidgetsBinding.instance.addPostFrameCallback((_) {
        if (mounted) _attachSharedPdf();
      });
    }
  }

  void _update() {
    if (mounted) setState(() {});
  }

  @override
  void dispose() {
    _title.dispose();
    _submission.removeListener(_update);
    _submission.dispose();
    super.dispose();
  }

  Future<void> _back() async {
    if (_saving || _picking || _confirming || _submission.outcomeUnknown) {
      return;
    }
    var leave = true;
    if (_title.text.isNotEmpty || _files.isNotEmpty) {
      _confirming = true;
      leave =
          await showDialog<bool>(
            context: context,
            builder: (context) => AppAlertDialog(
              title: const Text('작성을 그만둘까요?'),
              content: const Text('아직 제출하지 않은 제목·첨부 선택은 사라져요.'),
              actions: [
                TextButton(
                  onPressed: () => Navigator.pop(context, false),
                  child: const Text('계속 작성'),
                ),
                TextButton(
                  onPressed: () => Navigator.pop(context, true),
                  child: const Text('작성 취소'),
                ),
              ],
            ),
          ) ??
          false;
      _confirming = false;
    }
    if (leave && mounted) {
      setState(() => _allowPop = true);
      Navigator.pop(context);
    }
  }

  Future<void> _attachSharedPdf() async {
    final pdf = _pendingSharedPdf;
    if (pdf != null) await _pick(sharedPdf: pdf);
  }

  TextbookApi? get _textbookLibrary {
    final repo = widget.repository;
    return repo is ApiStudyRepository && repo.supportsTextbookMapping
        ? repo.pdfSelection?.textbookApi
        : null;
  }

  Future<TextbookFile?> _pickSavedPdf(TextbookApi api) async {
    int? offset = 0;
    while (mounted && offset != null) {
      final result = await api.list(offset: offset);
      if (!mounted) return null;
      final action = await showDialog<Object>(
        context: context,
        builder: (dialog) => SimpleDialog(
          title: const Text('내 비공개 PDF'),
          children: [
            if (result.items.isEmpty)
              const Padding(
                padding: EdgeInsets.all(16),
                child: Text('이 목록에 PDF가 없어요.'),
              ),
            for (final file in result.items)
              SimpleDialogOption(
                onPressed: () => Navigator.pop(dialog, file),
                child: Text(
                  'PDF ${file.fileId.substring(0, 8)} · ${file.pageCount}쪽',
                ),
              ),
            if (result.nextOffset != null)
              SimpleDialogOption(
                onPressed: () => Navigator.pop(dialog, result.nextOffset),
                child: const Text('다음 PDF 목록'),
              ),
          ],
        ),
      );
      if (action is TextbookFile) return action;
      offset = action is int ? action : null;
    }
    return null;
  }

  Future<void> _pick({StudyAttachment? sharedPdf, bool saved = false}) async {
    setState(() {
      _picking = true;
      _error = null;
    });
    try {
      String? sourceFileId;
      List<StudyAttachment> files;
      if (saved) {
        final api = _textbookLibrary;
        if (api == null) return;
        final source = await _pickSavedPdf(api);
        if (!mounted || source == null) return;
        if (source.pageCount > AttachmentService.maxSourcePdfPages ||
            source.byteSize > AttachmentService.maxBytes) {
          throw const FormatException('교재 원본은 400페이지·10MiB 이하여야 해요.');
        }
        final content = await api.download(source.fileId);
        if (content.length != source.byteSize) {
          throw const FormatException('저장한 PDF의 크기를 확인해주세요.');
        }
        sourceFileId = source.fileId;
        files = [
          StudyAttachment(
            id: source.fileId,
            name: 'PDF ${source.fileId.substring(0, 8)}.pdf',
            bytes: content,
          ),
        ];
      } else {
        files = sharedPdf == null ? await _attachments.pick() : [sharedPdf];
      }
      if (!mounted) return;
      if (files.isEmpty) return;
      final prepared = await preparePdfAttachments(
        context: context,
        repository: widget.repository,
        picked: files,
        existing: _files,
        sourceFileId: sourceFileId,
      );
      if (!mounted || prepared == null || prepared.isEmpty) return;
      await AttachmentService.validatePageLimit([..._files, ...prepared]);
      if (!mounted) return;
      setState(() {
        _files.addAll(prepared);
        if (sharedPdf != null) _pendingSharedPdf = null;
      });
      _submission.syncFiles(_files);
    } catch (e) {
      if (mounted) {
        setState(
          () => _error = switch (e) {
            FormatException(:final message) => message,
            ApiFailure(:final message) => message,
            _ => '파일을 읽지 못했어요. 다시 선택해주세요.',
          },
        );
      }
    } finally {
      if (mounted) setState(() => _picking = false);
    }
  }

  String get _pdfAttachmentHint {
    final repository = widget.repository;
    return repository is ApiStudyRepository && repository.supportsPdfRange
        ? '원본 PDF 최대 400쪽 · 제출할 쪽을 선택할 수 있어요.'
        : 'PDF는 전체 쪽을 첨부해요.';
  }

  Future<void> _submit() async {
    if (_saving || _picking || !_form.currentState!.validate()) return;
    try {
      AttachmentService.validateFiles(_files);
    } on FormatException catch (error) {
      setState(() => _error = error.message);
      return;
    }
    setState(() {
      _saving = true;
      _error = null;
    });
    try {
      final record = await _submission.submit(
        session: widget.session,
        title: _title.text,
        type: _type,
        files: List.of(_files),
      );
      if (!mounted) return;
      if (record == null) {
        setState(() => _saving = false);
        return;
      }
      _openRecord(record);
    } catch (_) {
      if (mounted) {
        setState(() {
          _saving = false;
          _error = '제출 저장에 실패했어요. 입력 내용은 유지되니 다시 시도해주세요.';
        });
      }
    }
  }

  Future<void> _reconcile() async {
    final record = await _submission.reconcile();
    if (mounted && record != null) _openRecord(record);
  }

  void _openRecord(StudySubmission record) {
    final b3 = B3Scope.active(context);
    if (b3 && record.status == SubmissionStatus.saved) {
      unawaited(widget.repository.submissions.evaluate(record.id));
    }
    setState(() {
      _allowPop = true;
      _saving = false;
    });
    Navigator.pushReplacement(
      context,
      MaterialPageRoute<void>(
        builder: (_) => b3
            ? EvaluationPage(repository: widget.repository, id: record.id)
            : RecordPage(repository: widget.repository, id: record.id),
      ),
    );
  }

  @override
  Widget build(BuildContext context) => PopScope(
    canPop: _allowPop,
    onPopInvokedWithResult: (didPop, _) {
      if (!didPop) _back();
    },
    child: B3Scope.active(context)
        ? _buildB3()
        : LearningPage(
            title: '학습 산출물 제출',
            onBack: _back,
            child: Form(
              key: _form,
              child: learningStack([
                if (widget.repository.isDemo) demoNotice,
                if (!widget.repository.isDemo)
                  const Text('제목은 현재 기기에서만 표시됩니다. 서버에 제출한 파일과 평가 결과는 저장됩니다.'),
                learningPanel('선택한 학습', [
                  Text(widget.session.subject.name),
                  Text(widget.session.units.map((u) => u.name).join(' · ')),
                  Text('학습 날짜 ${studyDate(widget.session.startedAt)}'),
                ]),
                Wrap(
                  spacing: 8,
                  children: [
                    for (final type in OutputType.values)
                      ChoiceChip(
                        label: Text(
                          type == OutputType.concept ? '개념 정리' : '문제 풀이',
                        ),
                        selected: _type == type,
                        onSelected: _saving || _submission.outcomeUnknown
                            ? null
                            : (_) => setState(() => _type = type),
                      ),
                  ],
                ),
                TextFormField(
                  controller: _title,
                  enabled: !_saving && !_submission.outcomeUnknown,
                  maxLength: 80,
                  decoration: const InputDecoration(labelText: '제목 / 개념 *'),
                  validator: (v) =>
                      v == null || v.trim().isEmpty ? '제목을 입력해주세요.' : null,
                ),
                const Text('공부한 사진이나 PDF를 첨부해주세요. 풀이 내용은 첨부 자료로 제출합니다.'),
                OutlinedButton(
                  onPressed: _saving || _picking || _submission.outcomeUnknown
                      ? null
                      : _pick,
                  child: Row(
                    mainAxisAlignment: MainAxisAlignment.center,
                    children: [
                      const Icon(Icons.attach_file_rounded, size: 20),
                      const SizedBox(width: 8),
                      Flexible(
                        child: Text(_picking ? '파일 읽는 중…' : '사진 · PDF 첨부'),
                      ),
                    ],
                  ),
                ),
                if (_textbookLibrary != null)
                  OutlinedButton(
                    onPressed: _saving || _picking || _submission.outcomeUnknown
                        ? null
                        : () => _pick(saved: true),
                    child: const Text('내 비공개 PDF에서 선택'),
                  ),
                if (_pendingSharedPdf != null)
                  OutlinedButton(
                    onPressed: _saving || _picking || _submission.outcomeUnknown
                        ? null
                        : _attachSharedPdf,
                    child: const Text('공유 PDF 다시 첨부'),
                  ),
                Text(
                  'JPG·JPEG·PNG·PDF / 합계 20쪽 / 파일당 10MB까지. $_pdfAttachmentHint',
                  style: const TextStyle(fontSize: 12, color: AppColors.muted),
                ),
                if (_files.isNotEmpty)
                  Text(
                    '첨부 합계 ${_files.fold<int>(0, (sum, f) => sum + (AttachmentService.knownPages(f) ?? 0))} / 20쪽',
                  ),
                for (final file in _files)
                  learningPanel(file.name, [
                    Text('${(file.bytes.length / 1024).toStringAsFixed(1)} KB'),
                    if (_submission.uploads[file.id] case final upload?) ...[
                      Text(switch (upload.phase) {
                        UploadPhase.waiting => '전송 대기 · 예시',
                        UploadPhase.sending => '전송 중 · 예시',
                        UploadPhase.completed => '전송 완료 · 예시',
                        UploadPhase.failed => '전송 실패 · 예시',
                      }),
                      if (upload.phase == UploadPhase.sending)
                        const LinearProgressIndicator(),
                    ],
                    if (!file.isPdf)
                      Image.memory(
                        file.previewBytes,
                        height: 100,
                        fit: BoxFit.contain,
                        errorBuilder: (_, _, _) =>
                            const Text('이미지를 표시하지 못했어요. 파일을 다시 확인해주세요.'),
                      ),
                    TextButton(
                      onPressed: _saving || _submission.outcomeUnknown
                          ? null
                          : () {
                              setState(() => _files.remove(file));
                              _submission.syncFiles(_files);
                            },
                      child: Text('${file.name} 삭제'),
                    ),
                  ]),
                if (_submission.previewControls != null)
                  ExpansionTile(
                    title: const Text('예시 평가 시나리오'),
                    subtitle: const Text('결과는 입력 내용과 무관하게 선택한 예시로 표시됩니다.'),
                    children: [
                      for (final scenario in DemoScenario.values)
                        ChoiceChip(
                          label: Text(switch (scenario) {
                            DemoScenario.normal => '정상 결과',
                            DemoScenario.transcriptionCheck => '읽은 내용 확인',
                            DemoScenario.multipleChecks => '여러 곳 확인',
                            DemoScenario.blurryPhoto => '사진 흐림 안내',
                            DemoScenario.insufficient => '풀이 근거 부족',
                            DemoScenario.recognitionFailure => '파일 인식 실패',
                            DemoScenario.evaluationFailure => '평가 실패',
                            DemoScenario.integrationWaiting => '평가 연결 대기',
                          }),
                          selected:
                              _submission.previewControls?.scenario == scenario,
                          onSelected: _saving || _submission.outcomeUnknown
                              ? null
                              : (_) => _submission.selectScenario(scenario),
                        ),
                    ],
                  ),
                if (_submission.previewControls != null)
                  ExpansionTile(
                    title: const Text('전송 상태 미리보기'),
                    subtitle: const Text('실제 전송 없이 실패·결과 확인 흐름을 검수해요.'),
                    children: [
                      Wrap(
                        spacing: 6,
                        children: [
                          for (final preview in TransferPreview.values)
                            ChoiceChip(
                              label: Text(switch (preview) {
                                TransferPreview.normal => '정상 전송',
                                TransferPreview.fileFailure => '파일 전송 1회 실패',
                                TransferPreview.unknownOutcome => '제출 응답 유실',
                              }),
                              selected:
                                  _submission.previewControls?.preview ==
                                  preview,
                              onSelected: _saving || _submission.outcomeUnknown
                                  ? null
                                  : (_) => _submission.selectPreview(preview),
                            ),
                        ],
                      ),
                    ],
                  ),
                if (_submission.error != null)
                  Text(
                    _submission.error!.message,
                    style: TextStyle(
                      color: Theme.of(context).colorScheme.error,
                    ),
                  ),
                if (_error != null)
                  Text(
                    _error!,
                    style: TextStyle(
                      color: Theme.of(context).colorScheme.error,
                    ),
                  ),
                if (_saving) const LinearProgressIndicator(),
                FilledButton(
                  onPressed: _saving || _picking || _submission.busy
                      ? null
                      : _submission.outcomeUnknown
                      ? _reconcile
                      : _submit,
                  child: Text(
                    _saving
                        ? '제출 저장 중…'
                        : _submission.busy
                        ? '결과 확인 중…'
                        : _submission.outcomeUnknown
                        ? '제출 결과 확인'
                        : '산출물 제출하기',
                  ),
                ),
              ]),
            ),
          ),
  );

  Future<void> _replacePicked(StudyAttachment previous) async {
    if (_saving || _picking || _submission.outcomeUnknown) return;
    setState(() {
      _picking = true;
      _error = null;
    });
    try {
      final picked = await _attachments.pick();
      if (!mounted || picked.isEmpty) return;
      final position = _files.indexOf(previous);
      if (position < 0) return;
      final replacements = await preparePdfAttachments(
        context: context,
        repository: widget.repository,
        picked: picked,
        existing: _files.where((f) => f.id != previous.id).toList(),
      );
      if (!mounted || replacements == null) return;
      final next = [
        ..._files.take(position),
        ...replacements,
        ..._files.skip(position + 1),
      ];
      AttachmentService.validateFiles(next);
      await AttachmentService.validatePageLimit(next);
      if (!mounted) return;
      setState(() {
        _files
          ..clear()
          ..addAll(next);
      });
      _submission.syncFiles(_files);
    } catch (error) {
      if (mounted) {
        setState(
          () => _error = switch (error) {
            FormatException(:final message) => message,
            ApiFailure(:final message) => message,
            _ => '교체할 파일을 읽지 못했어요. 기존 첨부는 유지했어요.',
          },
        );
      }
    } finally {
      if (mounted) setState(() => _picking = false);
    }
  }

  Widget _buildB3() {
    final locked = _saving || _picking || _submission.outcomeUnknown;
    return B3Page(
      title: '풀이 올리기',
      onBack: _back,
      footer: [
        if (_saving || _submission.busy) const LinearProgressIndicator(),
        B3Button(
          radius: 18,
          label: _saving
              ? '제출 저장 중…'
              : _submission.busy
              ? '결과 확인 중…'
              : _submission.outcomeUnknown
              ? '제출 결과 확인'
              : '제출하고 평가받기',
          onPressed: _saving || _picking || _submission.busy
              ? null
              : _submission.outcomeUnknown
              ? _reconcile
              : _submit,
        ),
        b3Caption('인식한 내용은 필요할 때 확인할 수 있어요.'),
      ],
      child: Form(
        key: _form,
        child: b3Stack([
          const B3Steps(2),
          const B3Speech('풀이를 보여줘!\n사진이나 PDF면 돼.'),
          Text(
            '${widget.session.subject.name} · ${widget.session.units.map((u) => u.name).join(' · ')}',
            style: const TextStyle(fontSize: 12, color: AppColors.muted),
          ),
          TextFormField(
            key: const Key('submission-title'),
            controller: _title,
            enabled: !locked,
            maxLength: 80,
            decoration: const InputDecoration(
              labelText: '제목',
              hintText: '공부한 내용을 짧게 적어주세요',
            ),
            validator: (value) =>
                value == null || value.trim().isEmpty ? '제목을 입력해주세요.' : null,
          ),
          Wrap(
            spacing: 8,
            children: [
              for (final type in OutputType.values)
                ChoiceChip(
                  label: Text(type == OutputType.concept ? '개념 정리' : '문제 풀이'),
                  selected: _type == type,
                  onSelected: locked
                      ? null
                      : (_) => setState(() => _type = type),
                  shape: const StadiumBorder(),
                  side: BorderSide.none,
                  labelStyle: const TextStyle(fontSize: 12),
                ),
            ],
          ),
          for (final file in _files)
            B3Card(
              padding: const EdgeInsets.all(12),
              child: b3Stack([
                ClipRRect(
                  borderRadius: BorderRadius.circular(10),
                  child: Container(
                    height: 100,
                    color: const Color(0xFFF8FAF5),
                    width: double.infinity,
                    child: file.isPdf
                        ? const Center(child: Text('PDF · 선택한 페이지'))
                        : Image.memory(
                            file.previewBytes,
                            fit: BoxFit.contain,
                            errorBuilder: (_, _, _) => const Center(
                              child: Text('미리보기를 읽지 못했어요. 파일을 다시 확인해주세요.'),
                            ),
                          ),
                  ),
                ),
                Row(
                  children: [
                    Expanded(
                      child: Text(
                        file.name,
                        maxLines: 2,
                        overflow: TextOverflow.ellipsis,
                        style: const TextStyle(
                          fontSize: 14,
                          fontWeight: FontWeight.w700,
                        ),
                      ),
                    ),
                    TextButton(
                      onPressed: locked ? null : () => _replacePicked(file),
                      child: const Text('교체'),
                    ),
                    TextButton(
                      onPressed: locked
                          ? null
                          : () {
                              setState(() => _files.remove(file));
                              _submission.syncFiles(_files);
                            },
                      child: const Text('삭제'),
                    ),
                  ],
                ),
                if (_submission.uploads[file.id] case final upload?)
                  b3Caption(switch (upload.phase) {
                    UploadPhase.waiting => '전송 대기',
                    UploadPhase.sending => '전송 중…',
                    UploadPhase.completed => '전송 완료',
                    UploadPhase.failed => '전송 실패 · 다시 시도할 수 있어요',
                  }),
              ], spacing: 8),
            ),
          OutlinedButton(
            onPressed: locked ? null : _pick,
            style: OutlinedButton.styleFrom(
              shape: RoundedRectangleBorder(
                borderRadius: BorderRadius.circular(14),
              ),
            ),
            child: Row(
              mainAxisAlignment: MainAxisAlignment.center,
              children: [
                const B3Icon('plus', size: 20),
                const SizedBox(width: 8),
                Flexible(child: Text(_picking ? '파일 읽는 중…' : '사진 · PDF 추가')),
              ],
            ),
          ),
          if (_textbookLibrary != null)
            OutlinedButton(
              onPressed: locked ? null : () => _pick(saved: true),
              child: const Text('내 비공개 PDF에서 선택'),
            ),
          if (_pendingSharedPdf != null)
            OutlinedButton(
              onPressed: locked ? null : _attachSharedPdf,
              child: const Text('공유 PDF 다시 첨부'),
            ),
          b3Caption(
            '${_files.fold<int>(0, (sum, file) => sum + (AttachmentService.knownPages(file) ?? 0))} / 20쪽 · 파일당 10MB까지\nJPG·JPEG·PNG·PDF · $_pdfAttachmentHint',
          ),
          if (_submission.error != null)
            Text(
              _submission.error!.message,
              style: const TextStyle(color: AppColors.error),
            ),
          if (_error != null)
            Text(_error!, style: const TextStyle(color: AppColors.error)),
          if (widget.repository.isDemo) ...[
            b3Caption('예시 모드 · 첨부는 서버에 전송하지 않아요.'),
            ExpansionTile(
              title: const Text('예시 채점·전송 설정', style: TextStyle(fontSize: 12)),
              children: [
                Wrap(
                  spacing: 6,
                  runSpacing: 6,
                  children: [
                    for (final scenario in DemoScenario.values)
                      ChoiceChip(
                        label: Text(
                          const {
                            DemoScenario.normal: '정상 결과',
                            DemoScenario.transcriptionCheck: '읽은 내용 확인',
                            DemoScenario.multipleChecks: '여러 곳 확인',
                            DemoScenario.blurryPhoto: '사진 흐림 안내',
                            DemoScenario.insufficient: '풀이 근거 부족',
                            DemoScenario.recognitionFailure: '파일 인식 실패',
                            DemoScenario.evaluationFailure: '평가 실패',
                            DemoScenario.integrationWaiting: '평가 연결 대기',
                          }[scenario]!,
                        ),
                        selected:
                            _submission.previewControls?.scenario == scenario,
                        onSelected: locked
                            ? null
                            : (_) => _submission.selectScenario(scenario),
                      ),
                  ],
                ),
                Wrap(
                  spacing: 6,
                  runSpacing: 6,
                  children: [
                    for (final preview in TransferPreview.values)
                      ChoiceChip(
                        label: Text(switch (preview) {
                          TransferPreview.normal => '정상 전송',
                          TransferPreview.fileFailure => '파일 전송 1회 실패',
                          TransferPreview.unknownOutcome => '제출 응답 유실',
                        }),
                        selected:
                            _submission.previewControls?.preview == preview,
                        onSelected: locked
                            ? null
                            : (_) => _submission.selectPreview(preview),
                      ),
                  ],
                ),
              ],
            ),
          ] else
            b3Caption('제목은 현재 기기에 표시하며 제출한 파일과 평가 결과는 서버에 저장해요.'),
        ]),
      ),
    );
  }
}
