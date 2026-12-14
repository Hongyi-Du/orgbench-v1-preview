You are working in `/workspace/datafusion`, a source tree checked out at
the base commit for this task. Implement the requested behavior in the source
tree, then run:

```bash
lolbench-submit
```

Do not stop after editing files, running tests, or describing the solution. The
task is complete only when `lolbench-submit` has created
`/logs/artifacts/solution.patch`. If that file does not exist, continue
working and run `lolbench-submit` again.

That command writes your implementation diff to
`/logs/artifacts/solution.patch`, which is the artifact the Harbor verifier
will grade. Before running `lolbench-submit`, clean or revert any test files
you created or modified; test files must not be included in the final
`solution.patch`.

This environment has no outbound internet access — `curl`/`wget`, `git fetch`/`clone`, package installs, and web fetch/search will all fail. Implement the requirements using only the code already in the workspace and your own knowledge; do not attempt to fetch or search external resources.

Now please implement the following requirements in the source tree:

---

# API to register behavior for Extension Types

### Is your feature request related to a problem or challenge?

This is is part of implementing LogicalTypes / Extension Types in DataFusion, as described by @findepi
- https://github.com/apache/datafusion/issues/12644

[ExtensionType](https://docs.rs/arrow-schema/56.2.0/arrow_schema/extension/trait.ExtensionType.html)s are defined using the metadata on an arrow `Field` (not the DataType) and stored physically as one of the existing arrow types. This system has the nice benefit that extension types can be processed (passed through) by systems that don't support them as their underlying arrow type, and then additional semantics added by systems that do.

As people continue using DataFusion to implement more sophisticated extension types such as geometry and geography (@paleolimbot) and Variant @friendlymatthew ), they are finding is important to customize certain operations that are currently hardcoded in DataFusion based on physical type.

Some example of operations where special semantics are sometimes needed for extension types
1. printing / displaying values (e.g. printing Variant values in a JSON like manner rather than their raw bytes)
2. casting values to/from other types
3. Comparing values (e.g. it is not correct to compare two variant values byte by byte)

There are a few challenges challenges now:
1. Extension type information is carried on [`Field`](https://docs.rs/arrow-schema/56.2.0/arrow_schema/struct.Field.html) (rather than DataType), and the [Field](https://docs.rs/arrow-schema/56.2.0/arrow_schema/struct.Field.html) is not yet available everywhere (though @paleolimbot and others are working on this)
2. Even once we have `Field` available everywhere, the callsites for many cast/print and binary operations call directly into the arrow kernels which have no way to customize behavior for extension types.

### Describe the solution you'd like

I think we need some sort of DataFusion API for users of extension types to specify and customize their behavior — a small, DataFusion-side companion to arrow's `ExtensionType` that the engine can consult wherever it currently hardcodes behavior on physical type.

### Describe alternatives you've considered

The shape that ended up working is a `DFExtensionType` trait (in `datafusion_common::types`), modeled on [`DFSchema`](https://docs.rs/datafusion/latest/datafusion/common/struct.DFSchema.html) the way I sketched — a DataFusion-side companion sitting alongside arrow-schema's [`ExtensionType`](https://docs.rs/arrow-schema/56.2.0/arrow_schema/extension/trait.ExtensionType.html). Trying it out, though, it didn't want to organize around a single `cast()`; it was more useful to keep it small and dyn-compatible (`Debug + Send + Sync`) so the engine can carry an `Arc<dyn DFExtensionType>` at the callsites:

```rust
/// DataFusion Extension Type support
pub trait DFExtensionType: Debug + Send + Sync {
    /// The underlying arrow "carrier" type the values are physically stored as.
    fn storage_type(&self) -> DataType;
    /// The metadata string to serialize back onto the arrow field.
    fn serialize_metadata(&self) -> Option<String>;
    /// Optionally supply a custom Arrow `ArrayFormatter` for this type;
    /// the default returns `Ok(None)`, i.e. fall back to arrow's own formatting.
    fn create_array_formatter<'a>(
        &self,
        array: &'a dyn Array,
        options: &FormatOptions<'a>,
    ) -> Result<Option<ArrayFormatter<'a>>> {
        Ok(None)
    }
}
```

So of the operations listed above, the first one we actually specialize is printing/displaying: `create_array_formatter` is the hook (its default `Ok(None)` just defers to the arrow kernel), while `storage_type` and `serialize_metadata` let the rest of the engine round-trip the type through arrow fields. `cast` and comparison can land later as further methods, exactly where the old `// .. other functions ...` placeholder was pointing.

The other half — registering these dynamically — didn't end up a bare `ctx.register_extension(Arc::new(...))` after all: a type such as `custom.shortened(n)` carries per-field metadata, so we need something that reads a field's metadata and *builds* the right instance rather than storing one fixed value. What worked (in `datafusion_expr::registry`) is a two-trait split. An `ExtensionTypeRegistration` names a type via `type_name(&self) -> &str` and constructs it from a field's metadata via `create_df_extension_type(&self, storage_type: &DataType, metadata: Option<&str>)`; `DefaultExtensionTypeRegistration::new_arc(factory)` is the ready-made implementation that wraps a constructor closure and hands back an `ExtensionTypeRegistrationRef`. Sitting above the registrations, the `ExtensionTypeRegistry` trait is what a session exposes: look a registration up by name with `extension_type_registration(name)` or list them all with `extension_type_registrations()`, mutate the set with `add_extension_type_registration` / `remove_extension_type_registration` (or `extend(&[...])` to bulk-add), and — the call the engine actually makes on the display path — turn a schema `Field` straight into an `Option<DFExtensionType>` with `create_extension_type_for_field(field)`. Both traits travel as the cheap `Arc` aliases `ExtensionTypeRegistryRef` and `ExtensionTypeRegistrationRef`.

For a concrete registry there's `MemoryExtensionTypeRegistry`: `new_empty()` (also its `Default`) for a blank one, `new_with_types(iter)` to seed it from a set of registrations, `From<HashMap<String, ExtensionTypeRegistrationRef>>` to build one from a map directly, and `all_extension_types()` to read back what's registered — plus `new_with_canonical_extension_types()`, which pre-registers the canonical arrow types (today just `arrow.uuid`).

Passing the registry "into the places they are needed" then rides on the session, as I'd hoped: `SessionStateBuilder::with_extension_type_registry(registry)` installs one, and any `Session` reads it back through `extension_type_registry()`, so the display path (and eventually cast/compare) can consult it. The payoff you can already see: with the canonical registry in place, an `arrow.uuid` column pretty-prints as a hex-dashed, 36-character UUID string (e.g. `00000000-0000-0000-0000-000000000000`) rather than its raw `FixedSizeBinary(16)` bytes.

## Linked Issue #12644 — Support Extension Types / User Defined Types in DataFusion

*Source: https://github.com/apache/datafusion/issues/12644*

### #12644: Support Extension Types / User Defined Types in DataFusion

### #12644: Is your feature request related to a problem or challenge?

Currently DataFusion provides a lot of built-in types which are useful when building applications / query engines on top of DataFusion. However, even plethora of types is not enough. DataFusion doesn't have types existing in other systems, limiting DataFusion applicability as "LLVM for query engines"

For example, these types commonly found in other systems do not exist today
- char(n)
- varchar(n)
- timestamp with time zone (a pair of "point in time" + "time zone" information; found in Oracle, Trino, Snowflake, etc.)
  - DataFusion currently uses Arrow `DataType` and the closest Arrow has is "timestamp(zone)" where each value is in _same_ zone
- timestamp with local time zone (point in time without zone information; found in Spark, Hive, PostgreSQL)
  - DataFusion currently uses Arrow `DataType` and the closest Arrow has is "timestamp(zone)" with eg UTC zone. however cast to varchar for "timestamp(UTC)" and for "timestamp with local time zone" should behave differently
- time with time zone
- JSON
  - DataFusion currently uses Arrow `DataType` and the closest Arrow has Utf8 potentially with some metadata information. Utf8 might be a perfect carrier type for JSON data, but "cast(json AS T)" and "cast(utf8 AS T)" are usually pretty different operations
- VARIANT (https://github.com/apache/datafusion/issues/10987)
- geospatial Geometry types (https://github.com/apache/datafusion/issues/7859)
- HLL (hyperloglog), digests (t-digest, q-digest, other statistical digests)
- extensions for applications building on top of DF; including user defined types (UDT) (https://github.com/apache/datafusion/issues/7923)
  - ability to provide _user_-defined types is even broader than ability to provide extension types ("_rust_-defined types")

### #12644: Describe the solution you'd like

1. Introduction of DataFusion own type system
   - this is generally covered by https://github.com/apache/datafusion/issues/11513 & https://github.com/apache/datafusion/issues/12622
2. Introduction of extensions in DataFusion type system allowing applications building on DataFusion to provide more types
   - the extension types -- not unlike DataFusion built-in types -- need to use Arrow types as "carrier type" for transporting
   - the Arrow type metadata weaved into schema _fields_ can be used to indicate use of extension types to the client, when data is returned to the user in Arrow form
   - for example, a "timestamp with time zone" type _could_ be represented as Struct with two fields: point_in_time, time_zone
4. Ability to dynamically find operations on types during function resolution or runtime
   - for example a `CAST(array<T> AS varchar)` needs to know how to do `cast(T AS varchar)`. It cannot delegate this logic fully to Arrow, because Arrow won't have a notion of extension types.
     - eg if "timestamp with time zone" uses a Struct as a carrier type, it still needs to define its own `cast(... AS varchar)`. It cannot use the default `cast(struct AS varchar)`.

### #12644: Describe alternatives you've considered

#### Everything is built-in

DataFusion could provide all types needed by applications building on top of DataFusion as built-in DataFusion types.
This would be easiest to implement, but could lead to scope-creep for the project. This could also lead to conflicts where types look the same but the desired behavior differs between applications building on top of DataFusion. For example Oracle's and Trino's "timestamp with time zone" can represent political zones while Snowflake's allows only fixed offsets.

#### No-op

Not providing extension types. This would limit DataFusion applicability.
DataFusion cannot be considered "LLVM for query engines" if it cannot serve as an engine, or potential engine, for existing popular query engines.

## Linked Reference: `arrow_schema::extension::ExtensionType` trait

*Source: https://docs.rs/arrow-schema/56.2.0/arrow_schema/extension/trait.ExtensionType.html*

### Trait Declaration

```rust
pub trait ExtensionType: Sized {
    type Metadata;

    const NAME: &'static str;

    // Required methods
    fn metadata(&self) -> &Self::Metadata;
    fn serialize_metadata(&self) -> Option<String>;
    fn deserialize_metadata(
        metadata: Option<&str>,
    ) -> Result<Self::Metadata, ArrowError>;
    fn supports_data_type(&self, data_type: &DataType) -> Result<(), ArrowError>;
    fn try_new(
        data_type: &DataType,
        metadata: Self::Metadata,
    ) -> Result<Self, ArrowError>;
}
```

### Overview

Extension types enable user-defined "extension" types by setting key-value pairs in the `Field` metadata structure using `EXTENSION_TYPE_NAME_KEY` and `EXTENSION_TYPE_METADATA_KEY`. Canonical extension types require the `canonical_extension_types` feature. Names beginning with `arrow.` are reserved for canonical extension types.

### Required Methods

- **`metadata()`** — returns a reference to the extension type's metadata, or `&()` if none.
- **`serialize_metadata()`** — returns the string representation used for the `EXTENSION_TYPE_METADATA_KEY` in field metadata, or `None` if no metadata is defined.
- **`deserialize_metadata(metadata: Option<&str>)`** — deserializes metadata from its string representation; errors on missing-but-required metadata, unexpected metadata, or parse failure.
- **`supports_data_type(data_type)`** — returns `Ok(())` if the given data type is supported.
- **`try_new(data_type, metadata)`** — constructs the extension type; errors if the data type is unsupported.

### Canonical Implementations

The crate provides (when `canonical_extension_types` is enabled):
- `Bool8` (`arrow.bool8`)
- `Json` (`arrow.json`)
- `Uuid` (`arrow.uuid`)
- `Opaque` (`arrow.opaque`)
- `FixedShapeTensor` (`arrow.fixed_shape_tensor`)
- `VariableShapeTensor` (`arrow.variable_shape_tensor`)

The trait is **not dyn compatible** — it cannot be used as a trait object.

## Linked Reference: `arrow_schema::Field` struct

*Source: https://docs.rs/arrow-schema/56.2.0/arrow_schema/struct.Field.html*

### Field Declaration

```rust
pub struct Field { /* private fields */ }
```

The `Field` struct describes a single column in a `Schema`, containing:
- `name`: the field's identifier
- `data_type`: the field's type specification
- `nullable`: whether null values are permitted
- `metadata`: key-value pairs for custom annotations

### Extension Type Methods

**Retrieval:**
- `extension_type_name() -> Option<&str>` — extension-type identifier from metadata.
- `extension_type_metadata() -> Option<&str>` — extension-specific metadata string.
- `try_extension_type<E>() -> Result<E, ArrowError>` — deserialize a specific extension type instance.
- `extension_type<E>()` — panicking variant of `try_extension_type`.
- `try_canonical_extension_type() -> Result<CanonicalExtensionType, ArrowError>` — returns canonical extension type (gated by feature).

**Mutation:**
- `try_with_extension_type<E>(E) -> Result<()>` — updates metadata with extension type details.
- `with_extension_type<E>(E) -> Self` — builder-style; panicking wrapper.

### Core Data Access
- `data_type() -> &DataType`
- `set_data_type(DataType)` / `with_data_type(DataType) -> Self`

### Field Purpose
Fields enable Arrow schema definitions to embed extension type information within metadata, supporting custom logical types layered atop standard Arrow data types.

## Linked Reference: `datafusion::common::DFSchema` struct

*Source: https://docs.rs/datafusion/latest/datafusion/common/struct.DFSchema.html*

### DFSchema Declaration

```rust
pub struct DFSchema { /* private fields */ }
```

### DFSchema Purpose
DFSchema wraps an Apache Arrow schema and associates relation (table) names with fields. It supports both qualified fields (with associated table names) and unqualified fields, enabling schema operations across multiple tables while maintaining field name uniqueness constraints. Cited in the issue as a template for a parallel `DFExtensionType` trait that would extend `ExtensionType` with DataFusion-specific behaviour.

### Key Methods

**Creation:** `empty()`, `try_from_qualified_schema()`, `from_unqualified_fields()`, `from_field_specific_qualified_schema()`

**Field Access:** `field()`, `qualified_field()`, `field_with_name()`, `field_with_qualified_name()`, `has_column()`, `columns()`

**Schema Operations:** `join()`, `merge()`, `strip_qualifiers()`, `replace_qualifier()`, `check_names()`

**Equivalence Checking:** `logically_equivalent_names_and_types()`, `has_equivalent_names_and_types()`, `datatype_is_logically_equal()`, `datatype_is_semantically_equal()`

---

# Parts

The proposal above is one deliverable. It is graded as a whole, on the final state of the source tree. For dividing the
work it can be seen as the following 5 parts. The list adds no requirement and fixes no interface, file or order;
whatever the proposal asks for and the list does not mention still counts.

1. **DFExtensionType trait in datafusion_common::types**: Define the dyn-compatible DFExtensionType trait for extension type carrier storage, metadata serialization, and optional custom array formatting.
2. **Extension type registration and registry traits**: Define the ExtensionTypeRegistration and ExtensionTypeRegistry traits, their Arc aliases, and the closure-backed DefaultExtensionTypeRegistration implementation in datafusion_expr::registry.
3. **MemoryExtensionTypeRegistry implementation**: Implement the concrete MemoryExtensionTypeRegistry for storing, querying, mutating, and initializing extension type registrations, including canonical extension types.
4. **Session registry wiring and display formatting**: Configure and expose the extension type registry on SessionStateBuilder and Session, and consult it on the display path.
5. **Canonical arrow.uuid extension type formatting**: Implement DataFusion extension type support for arrow.uuid so UUID columns display as dashed hex strings instead of raw bytes.
