<?php
/**
 * 把工作台导出的知识包写入 GEOFlow 的 knowledge_bases / knowledge_chunks。
 * 用法：php /tmp/import_kb.php /tmp/kb-import.json
 */

$path = $argv[1] ?? '/tmp/kb-import.json';
if (!is_file($path)) {
    fwrite(STDERR, "找不到 $path\n");
    exit(1);
}
$items = json_decode(file_get_contents($path), true);
if (!is_array($items)) {
    fwrite(STDERR, "JSON 解析失败\n");
    exit(1);
}

$pdo = new PDO('pgsql:host=postgres;port=5432;dbname=geo_flow', 'geo_user', 'geo_password', [
    PDO::ATTR_ERRMODE => PDO::ERRMODE_EXCEPTION,
]);

// 嵌入模型 id（没有就建一个）
$modelId = $pdo->query("SELECT id FROM ai_models WHERE model_id='text-embedding-v3' LIMIT 1")->fetchColumn();
if (!$modelId) {
    $stmt = $pdo->prepare(
        "INSERT INTO ai_models(name, api_key, model_id, model_type, api_url, status, owner_admin_id, access_scope, created_at, updated_at)
         VALUES(?,?,?,?,?,?,?,?,now(),now()) RETURNING id");
    $stmt->execute([
        'DashScope · text-embedding-v3',
        'sk-ws-placeholder',
        'text-embedding-v3',
        'embedding',
        'https://dashscope.aliyuncs.com/compatible-mode/v1',
        'active', 1, 'user_content',
    ]);
    $modelId = $stmt->fetchColumn();
}
echo "embedding model id = $modelId\n";

$totalKb = 0;
$totalChunk = 0;

foreach ($items as $kb) {
    $name = trim($kb['name']);

    // 同名知识库视为重同步：删掉重建（chunks 会级联删除）
    $old = $pdo->prepare("SELECT id FROM knowledge_bases WHERE name=? AND source_type='document'");
    $old->execute([$name]);
    foreach ($old->fetchAll(PDO::FETCH_COLUMN) as $oid) {
        $pdo->prepare("DELETE FROM knowledge_bases WHERE id=?")->execute([$oid]);
    }

    $gen = sprintf('%s-%s-%s-%s-%s',
        substr(md5(uniqid('', true)), 0, 8), substr(md5(uniqid('', true)), 8, 4),
        substr(md5(uniqid('', true)), 12, 4), substr(md5(uniqid('', true)), 16, 4),
        substr(md5(uniqid('', true)), 20, 12));

    $stmt = $pdo->prepare(
        "INSERT INTO knowledge_bases
         (name, description, content, character_count, word_count, file_type,
          chunk_sync_status, chunk_source_hash, chunk_serving_generation,
          chunk_serving_source_hash, chunk_manifest_hash, chunk_synced_at,
          chunk_embedding_dimensions, chunk_embedding_provider,
          chunk_embedding_model_id, chunk_sync_embedding_model_id,
          ai_quality_content_length, ai_quality_content_hash,
          review_status, source_type, risk_level, created_at, updated_at)
         VALUES (?,?,?,?,?,?,  ?,?,?,?,?,now(),  ?,?,?,?,  ?,?,  ?,?,?,now(),now())
         RETURNING id");
    $stmt->execute([
        $name, $kb['description'] ?? '', $kb['content'],
        $kb['character_count'] ?? mb_strlen($kb['content']),
        $kb['word_count'] ?? mb_strlen($kb['content']),
        'markdown',
        'ready', $kb['source_hash'], $gen, $kb['source_hash'], $kb['source_hash'],
        1024, 'dashscope', $modelId, $modelId,
        // 这两个字段不填，GEOFlow 的 AI 质检会判定「知识库正文为空」
        $kb['character_count'] ?? mb_strlen($kb['content']), $kb['source_hash'],
        'approved', 'document', 'low',
    ]);
    $kbId = $stmt->fetchColumn();
    $totalKb++;

    $ins = $pdo->prepare(
        "INSERT INTO knowledge_chunks
         (knowledge_base_id, chunk_index, content, content_hash, token_count,
          section_path, chunk_strategy, source_hash, generation_key,
          embedding_json, embedding_model_id, embedding_dimensions, embedding_provider)
         VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)");
    foreach ($kb['chunks'] as $i => $c) {
        $ins->execute([
            $kbId, $i, $c['content'], $c['content_hash'], $c['token_count'],
            $c['section_path'], 'structured_rule', $kb['source_hash'], $gen,
            json_encode($c['embedding']), $modelId, 1024, 'dashscope',
        ]);
        $totalChunk++;
    }
    echo "  ✓ {$name}：kb#{$kbId} " . count($kb['chunks']) . " 段\n";
}

echo "\n完成：{$totalKb} 个知识库，{$totalChunk} 段\n";