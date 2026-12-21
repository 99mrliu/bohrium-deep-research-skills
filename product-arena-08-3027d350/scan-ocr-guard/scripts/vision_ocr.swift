import AppKit
import Foundation
import Vision

// Optional macOS OCR backend. No model downloads or network access are used.
// Coordinates in JSON/TSV are top-left-origin pixels; JSON also has normalized boxes.

struct Token: Codable {
    let text: String
    let bbox: [Double]
    let bboxNormalized: [Double]
    let confidence: Double
    let confidenceBasis: String

    enum CodingKeys: String, CodingKey {
        case text, bbox, confidence
        case bboxNormalized = "bbox_normalized"
        case confidenceBasis = "confidence_basis"
    }
}

struct Line: Codable {
    let lineId: Int
    let text: String
    let bbox: [Double]
    let bboxNormalized: [Double]
    let confidence: Double
    let tokens: [Token]

    enum CodingKeys: String, CodingKey {
        case text, bbox, confidence, tokens
        case lineId = "line_id"
        case bboxNormalized = "bbox_normalized"
    }
}

struct Page: Codable {
    let image: String
    let imageWidth: Int
    let imageHeight: Int
    let backend: String
    let lines: [Line]
    let warnings: [String]

    enum CodingKeys: String, CodingKey {
        case image, backend, lines, warnings
        case imageWidth = "image_width"
        case imageHeight = "image_height"
    }
}

let tsvHeader = "level\tpage\tblock\tparagraph\tline\tword\tleft\ttop\twidth\theight\tconfidence\ttext"

func fail(_ message: String) -> Never {
    FileHandle.standardError.write(Data((message + "\n").utf8))
    exit(2)
}

func normalizedTopLeft(_ box: CGRect) -> [Double] {
    return [box.minX, 1.0 - box.maxY, box.width, box.height].map { Double($0) }
}

func pixels(_ normalized: [Double], _ width: Int, _ height: Int) -> [Double] {
    let values = [normalized[0] * Double(width), normalized[1] * Double(height),
                  normalized[2] * Double(width), normalized[3] * Double(height)]
    return values.map { ($0 * 1000).rounded() / 1000 }
}

func cleanTsv(_ text: String) -> String {
    return text.replacingOccurrences(of: "\t", with: " ")
        .replacingOccurrences(of: "\r", with: " ")
        .replacingOccurrences(of: "\n", with: " ")
}

func confidence(_ value: Float) -> Double {
    return Double((value * 100000).rounded() / 100000)
}

var outputDir: String? = nil
var languageArgument = ""
var images: [String] = []
var index = 1
while index < CommandLine.arguments.count {
    let argument = CommandLine.arguments[index]
    if argument == "--output-dir" {
        index += 1
        if index >= CommandLine.arguments.count { fail("--output-dir requires a path") }
        outputDir = CommandLine.arguments[index]
    } else if argument == "--languages" {
        index += 1
        if index >= CommandLine.arguments.count { fail("--languages requires a comma-separated value") }
        languageArgument = CommandLine.arguments[index]
    } else if argument == "--help" {
        print("swift vision_ocr.swift --output-dir DIR [--languages en-US,zh-Hans] IMAGE...")
        exit(0)
    } else if argument.hasPrefix("--") {
        fail("Unknown argument: \(argument)")
    } else {
        images.append(argument)
    }
    index += 1
}

guard let destination = outputDir, !images.isEmpty else {
    fail("Usage: swift vision_ocr.swift --output-dir DIR [--languages en-US,zh-Hans] IMAGE...")
}
try? FileManager.default.createDirectory(atPath: destination, withIntermediateDirectories: true)
let languages = languageArgument.split(separator: ",").map { String($0) }
var failed = false

for imagePath in images {
    let url = URL(fileURLWithPath: imagePath)
    let stem = url.deletingPathExtension().lastPathComponent
    let jsonURL = URL(fileURLWithPath: destination).appendingPathComponent(stem + ".json")
    let tsvURL = URL(fileURLWithPath: destination).appendingPathComponent(stem + ".tsv")
    var rows = [tsvHeader]
    var warnings: [String] = []
    var outputLines: [Line] = []
    var width = 0
    var height = 0

    do {
        guard let nsImage = NSImage(contentsOf: url) else { throw NSError(domain: "VisionOCR", code: 1, userInfo: [NSLocalizedDescriptionKey: "Cannot decode image"]) }
        var rect = NSRect.zero
        guard let cgImage = nsImage.cgImage(forProposedRect: &rect, context: nil, hints: nil) else {
            throw NSError(domain: "VisionOCR", code: 2, userInfo: [NSLocalizedDescriptionKey: "Cannot create CGImage"])
        }
        width = cgImage.width
        height = cgImage.height
        let request = VNRecognizeTextRequest()
        request.recognitionLevel = .accurate
        request.usesLanguageCorrection = false
        if !languages.isEmpty { request.recognitionLanguages = languages }
        let handler = VNImageRequestHandler(cgImage: cgImage, orientation: .up, options: [:])
        try handler.perform([request])
        let observations = (request.results ?? []).sorted {
            let y0 = 1.0 - $0.boundingBox.maxY
            let y1 = 1.0 - $1.boundingBox.maxY
            return abs(y0 - y1) > 0.005 ? y0 < y1 : $0.boundingBox.minX < $1.boundingBox.minX
        }

        for (lineIndex, observation) in observations.enumerated() {
            guard let candidate = observation.topCandidates(1).first else { continue }
            let text = candidate.string
            let lineNormalized = normalizedTopLeft(observation.boundingBox)
            let linePixels = pixels(lineNormalized, width, height)
            let lineNumber = lineIndex + 1
            var tokens: [Token] = []
            let nsText = text as NSString
            nsText.enumerateSubstrings(in: NSRange(location: 0, length: nsText.length), options: [.byWords]) { substring, range, _, _ in
                guard let substring = substring, let swiftRange = Range(range, in: text),
                      let box = try? candidate.boundingBox(for: swiftRange) else { return }
                let tokenNormalized = normalizedTopLeft(box.boundingBox)
                let tokenPixels = pixels(tokenNormalized, width, height)
                let token = Token(text: substring, bbox: tokenPixels, bboxNormalized: tokenNormalized,
                                  confidence: confidence(candidate.confidence), confidenceBasis: "line_candidate_inherited")
                tokens.append(token)
                rows.append(["token", "1", "1", "1", String(lineNumber), String(tokens.count),
                             String(tokenPixels[0]), String(tokenPixels[1]), String(tokenPixels[2]), String(tokenPixels[3]),
                             String(token.confidence), cleanTsv(substring)].joined(separator: "\t"))
            }
            if tokens.isEmpty && !text.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty {
                warnings.append("Line \(lineNumber): Vision returned no token ranges; line confidence remains available")
            }
            let line = Line(lineId: lineNumber, text: text, bbox: linePixels, bboxNormalized: lineNormalized,
                            confidence: confidence(candidate.confidence), tokens: tokens)
            outputLines.append(line)
            rows.append(["line", "1", "1", "1", String(lineNumber), "0",
                         String(linePixels[0]), String(linePixels[1]), String(linePixels[2]), String(linePixels[3]),
                         String(line.confidence), cleanTsv(text)].joined(separator: "\t"))
        }
    } catch {
        failed = true
        warnings.append("Vision OCR failed: \(error.localizedDescription)")
        FileHandle.standardError.write(Data("\(imagePath): \(error.localizedDescription)\n".utf8))
    }

    // Line rows precede their token rows for streaming consumers.
    var orderedRows = [tsvHeader]
    for line in outputLines {
        let row = rows.first { $0.hasPrefix("line\t1\t1\t1\t\(line.lineId)\t") }
        if let row = row { orderedRows.append(row) }
        for tokenIndex in tokensIn(line: line).indices {
            let prefix = "token\t1\t1\t1\t\(line.lineId)\t\(tokenIndex + 1)\t"
            if let row = rows.first(where: { $0.hasPrefix(prefix) }) { orderedRows.append(row) }
        }
    }
    if outputLines.isEmpty && rows.count > 1 { orderedRows = rows }
    let page = Page(image: imagePath, imageWidth: width, imageHeight: height,
                    backend: "swift-vision", lines: outputLines, warnings: warnings)
    let encoder = JSONEncoder()
    encoder.outputFormatting = [.prettyPrinted, .sortedKeys]
    do {
        try encoder.encode(page).write(to: jsonURL)
        try orderedRows.joined(separator: "\n").appending("\n").write(to: tsvURL, atomically: true, encoding: .utf8)
    } catch {
        failed = true
        FileHandle.standardError.write(Data("Cannot write OCR output: \(error.localizedDescription)\n".utf8))
    }
}

func tokensIn(line: Line) -> [Token] { return line.tokens }
if failed { exit(2) }
