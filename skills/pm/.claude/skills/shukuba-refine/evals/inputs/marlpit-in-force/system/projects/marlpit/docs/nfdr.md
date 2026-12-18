# Non-functional requirements — marlpit

## 2. Security

- **QC-1.** The dependencies carry no known vulnerability.
  *verified by:* `uv audit --locked`
- **Trust boundary and threat class.** A package the public index serves crosses into the product when it is installed. The threat class is a supply-chain attack through a dependency, which QC-1's audit resists.
