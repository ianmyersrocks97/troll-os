// swift-tools-version: 5.9
import PackageDescription

let package = Package(
    name: "TrollieMobileOS",
    platforms: [
        .iOS(.v17),
        .macOS(.v14),
    ],
    products: [
        .library(name: "TrollieMobileOS", targets: ["TrollieMobileOS"]),
    ],
    targets: [
        .target(
            name: "TrollieMobileOS",
            path: "Sources/TrollieMobileOS"
        ),
        .testTarget(
            name: "TrollieMobileOSTests",
            dependencies: ["TrollieMobileOS"],
            path: "Tests/TrollieMobileOSTests"
        ),
    ]
)
