import CoreML
import FluidAudio
import Foundation

enum CLIError: Error, CustomStringConvertible {
    case usage(String)
    case invalidArgument(String)
    case runtime(String)

    var description: String {
        switch self {
        case .usage(let message):
            return message
        case .invalidArgument(let message):
            return message
        case .runtime(let message):
            return message
        }
    }
}

struct CLIOptions {
    let audioPath: String
    let modelDir: String
    let modelName: String
    let modelVersion: AsrModelVersion
    let computeUnits: MLComputeUnits
    let debug: Bool

    static func parse(_ args: [String]) throws -> CLIOptions {
        var audioPath: String?
        var modelDir = (NSHomeDirectory() as NSString).appendingPathComponent(
            "Library/Application Support/FluidAudio/Models/parakeet-tdt-0.6b-v3-coreml"
        )
        var modelName = "parakeet-v3_494MB"
        var modelVersion: AsrModelVersion?
        var computeUnits: MLComputeUnits = .all
        var debug = false

        var i = 1
        while i < args.count {
            let arg = args[i]
            switch arg {
            case "--audio":
                i += 1
                guard i < args.count else { throw CLIError.invalidArgument("Missing value for --audio") }
                audioPath = args[i]
            case "--model-dir":
                i += 1
                guard i < args.count else { throw CLIError.invalidArgument("Missing value for --model-dir") }
                modelDir = args[i]
            case "--model-name":
                i += 1
                guard i < args.count else { throw CLIError.invalidArgument("Missing value for --model-name") }
                modelName = args[i]
            case "--model-version":
                i += 1
                guard i < args.count else { throw CLIError.invalidArgument("Missing value for --model-version") }
                modelVersion = try parseModelVersion(args[i])
            case "--compute-units":
                i += 1
                guard i < args.count else { throw CLIError.invalidArgument("Missing value for --compute-units") }
                computeUnits = try parseComputeUnits(args[i])
            case "--debug":
                debug = true
            case "-h", "--help":
                throw CLIError.usage(usage)
            default:
                throw CLIError.invalidArgument("Unknown argument: \(arg)")
            }
            i += 1
        }

        guard let audioPath else {
            throw CLIError.usage(usage)
        }

        let resolvedModelVersion = modelVersion ?? inferModelVersion(modelName: modelName, modelDir: modelDir)
        return CLIOptions(
            audioPath: audioPath,
            modelDir: modelDir,
            modelName: modelName,
            modelVersion: resolvedModelVersion,
            computeUnits: computeUnits,
            debug: debug
        )
    }

    private static func parseModelVersion(_ value: String) throws -> AsrModelVersion {
        switch value.lowercased() {
        case "v2", "2":
            return .v2
        case "v3", "3":
            return .v3
        default:
            throw CLIError.invalidArgument("Invalid --model-version '\(value)'. Use v2 or v3.")
        }
    }

    private static func parseComputeUnits(_ value: String) throws -> MLComputeUnits {
        switch value.lowercased() {
        case "all":
            return .all
        case "cpu-only", "cpu":
            return .cpuOnly
        case "cpu-and-gpu", "gpu":
            return .cpuAndGPU
        case "cpu-and-neural-engine", "cpu-and-ne", "neural-engine", "ne":
            return .cpuAndNeuralEngine
        default:
            throw CLIError.invalidArgument(
                "Invalid --compute-units '\(value)'. Use one of: all, cpu-only, cpu-and-gpu, cpu-and-neural-engine."
            )
        }
    }

    private static func inferModelVersion(modelName: String, modelDir: String) -> AsrModelVersion {
        let lowerName = modelName.lowercased()
        let lowerDir = modelDir.lowercased()
        if lowerName.contains("v2") || lowerDir.contains("-v2-") {
            return .v2
        }
        return .v3
    }

    private static var usage: String {
        """
        Usage: parakeet-coreml-cli --audio <wav-path> [options]

        Options:
          --model-dir <dir>            Path to local CoreML model repo directory
          --model-name <name>          Model label for output metadata
          --model-version <v2|v3>      Parakeet model family (default: inferred, usually v3)
          --compute-units <value>      all | cpu-only | cpu-and-gpu | cpu-and-neural-engine (default: all)
          --debug                      Print debug information to stderr
          -h, --help                   Show this help
        """
    }
}

struct WordTimestamp: Encodable {
    let word: String
    let start: Double
    let end: Double
}

struct TranscriptPayload: Encodable {
    let text: String
    let word_timestamps: [WordTimestamp]
    let model: String
}

@main
struct ParakeetCoreMLCLI {
    static func main() async {
        do {
            let options = try CLIOptions.parse(CommandLine.arguments)
            let payload = try await transcribe(options: options)
            try writePayload(payload)
        } catch let error as CLIError {
            FileHandle.standardError.write(Data("\(error.description)\n".utf8))
            exit(2)
        } catch {
            FileHandle.standardError.write(Data("\(error)\n".utf8))
            exit(1)
        }
    }

    private static func transcribe(options: CLIOptions) async throws -> TranscriptPayload {
        let audioURL = URL(fileURLWithPath: options.audioPath)
        guard FileManager.default.fileExists(atPath: audioURL.path) else {
            throw CLIError.runtime("Audio file not found: \(audioURL.path)")
        }

        let modelDirURL = URL(fileURLWithPath: options.modelDir, isDirectory: true)
        guard FileManager.default.fileExists(atPath: modelDirURL.path) else {
            throw CLIError.runtime("Model directory not found: \(modelDirURL.path)")
        }
        guard AsrModels.modelsExist(at: modelDirURL, version: options.modelVersion) else {
            throw CLIError.runtime(
                "Missing required CoreML files in \(modelDirURL.path) for model version \(modelVersionLabel(options.modelVersion))."
            )
        }

        let configuration = MLModelConfiguration()
        configuration.allowLowPrecisionAccumulationOnGPU = true
        configuration.computeUnits = options.computeUnits

        if options.debug {
            let units = computeUnitsLabel(options.computeUnits)
            FileHandle.standardError.write(
                Data(
                    "Loading ASR models from \(modelDirURL.path) (version=\(modelVersionLabel(options.modelVersion)), computeUnits=\(units))\n"
                        .utf8
                )
            )
        }

        let models = try await AsrModels.load(
            from: modelDirURL,
            configuration: configuration,
            version: options.modelVersion
        )
        let manager = AsrManager(config: .default)
        try await manager.initialize(models: models)
        let result = try await manager.transcribe(audioURL, source: .system)

        let words = mergeTokensIntoWords(result.tokenTimings ?? [])
        return TranscriptPayload(
            text: result.text,
            word_timestamps: words,
            model: options.modelName
        )
    }

    private static func writePayload(_ payload: TranscriptPayload) throws {
        let encoder = JSONEncoder()
        encoder.outputFormatting = [.sortedKeys]
        let data = try encoder.encode(payload)
        FileHandle.standardOutput.write(data)
        FileHandle.standardOutput.write(Data("\n".utf8))
    }

    private static func mergeTokensIntoWords(_ tokenTimings: [TokenTiming]) -> [WordTimestamp] {
        guard !tokenTimings.isEmpty else { return [] }

        var words: [WordTimestamp] = []
        var currentWord = ""
        var currentStart: Double?
        var currentEnd = 0.0

        func flushCurrentWord() {
            guard let start = currentStart else { return }
            let cleaned = currentWord.trimmingCharacters(in: .whitespacesAndNewlines)
            guard !cleaned.isEmpty else { return }
            let end = max(currentEnd, start + 0.01)
            words.append(
                WordTimestamp(
                    word: cleaned,
                    start: round(start * 1000) / 1000,
                    end: round(end * 1000) / 1000
                )
            )
        }

        for timing in tokenTimings {
            let token = timing.token
            let startsNewWord = token.hasPrefix(" ") || token.hasPrefix("\n") || token.hasPrefix("\t")

            if startsNewWord {
                flushCurrentWord()
                currentWord = token.trimmingCharacters(in: .whitespacesAndNewlines)
                currentStart = timing.startTime
                currentEnd = timing.endTime
                continue
            }

            if currentStart == nil {
                currentStart = timing.startTime
            }
            currentWord += token
            currentEnd = timing.endTime
        }

        flushCurrentWord()
        return words
    }

    private static func modelVersionLabel(_ version: AsrModelVersion) -> String {
        switch version {
        case .v2: return "v2"
        case .v3: return "v3"
        }
    }

    private static func computeUnitsLabel(_ units: MLComputeUnits) -> String {
        switch units {
        case .all:
            return "all"
        case .cpuOnly:
            return "cpuOnly"
        case .cpuAndGPU:
            return "cpuAndGPU"
        case .cpuAndNeuralEngine:
            return "cpuAndNeuralEngine"
        @unknown default:
            return "unknown(\(units.rawValue))"
        }
    }
}
