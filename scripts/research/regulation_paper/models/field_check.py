from __future__ import annotations

# Standard Library Imports.
import math
from datetime import date, datetime
from typing import Dict, List, Optional, Sequence, Tuple, Union

# Third Party Imports.
from pydantic import JsonValue

# First Party Imports.
from scripts.research.regulation_paper.models.exception import (
    InvalidStudyChoiceError,
    InvalidStudyDateError,
    InvalidStudyFlagError,
    InvalidStudyListError,
    InvalidStudyNumberError,
    InvalidStudyTextError,
    StudyModelError,
)

type RawValue = Union[JsonValue, date, datetime]


class StudyFieldCheck:
    """Check the raw fields of the study's models, raising a study error on a value pydantic would reject.

    Notes:
        - Every field validator of the study's models calls one of these checks in `before` mode, so a bad value of
          the YAML, the database or a check is reported with what it is and what was expected (a `StudyModelError`,
          wrapped by pydantic in its `ValidationError`), rather than by a generic type error.
        - A check returns the value cleaned (trimmed, converted), which pydantic then validates as usual.
        - It logs nothing: it runs inside the models, which log nothing either.
    """

    def __init__(self) -> None:
        """Initialize the checks (they hold no state)."""

    ############################
    # Internal Helpers Methods #
    ############################

    def _range(self, low: Optional[float], high: Optional[float], strict_low: bool, integer: bool) -> str:
        """Describe a range.

        Args:
            low (Optional[float]): The lowest value, if any.
            high (Optional[float]): The highest value, if any.
            strict_low (bool): Whether the lowest value is excluded.
            integer (bool): Whether a whole number is expected.

        Returns:
            str: The range, e.g. `a number from 0 to 100`.
        """
        noun = "a whole number" if integer else "a number"
        if low is not None and high is not None:
            return f"{noun} from {low:g}{' (excluded)' if strict_low else ''} to {high:g}"
        if low is not None:
            return f"{noun} {'above' if strict_low else 'of at least'} {low:g}"
        return f"{noun} of at most {high:g}" if high is not None else f"a finite {noun}"

    ############################
    # Publicly Exposed Methods #
    ############################

    def text(self, value: RawValue, kind: str, maximum: int, minimum: int = 1, optional: bool = False) -> Optional[str]:
        """Check a text.

        Args:
            value (RawValue): The raw value.
            kind (str): What the text is.
            maximum (int): Its most characters.
            minimum (int): Its fewest characters (0 accepts an empty text).
            optional (bool): Whether it may be missing (`None` or blank).

        Returns:
            Optional[str]: The text, trimmed, `None` when optional and missing.

        Raises:
            InvalidStudyTextError: If it is not a string, or is too short or too long.
        """
        expected = f"a text of {minimum} to {maximum} characters"
        if value is None and optional:
            return None
        if not isinstance(value, str):
            raise InvalidStudyTextError(kind, repr(value), expected)
        text = value.strip()
        if not text and optional:
            return None
        if not minimum <= len(text) <= maximum:
            raise InvalidStudyTextError(kind, text, expected)
        return text

    def number(
        self,
        value: RawValue,
        kind: str,
        low: Optional[float] = None,
        high: Optional[float] = None,
        strict_low: bool = False,
        optional: bool = False,
        integer: bool = False,
    ) -> Optional[float]:
        """Check a number.

        Args:
            value (RawValue): The raw value (a number, a decimal from the database, or a text holding one).
            kind (str): What the number is.
            low (Optional[float]): The lowest value, if any.
            high (Optional[float]): The highest value, if any.
            strict_low (bool): Whether the lowest value is excluded.
            optional (bool): Whether it may be `None`.
            integer (bool): Whether a whole number is expected (it is then returned as an integer).

        Returns:
            Optional[float]: The number (an `int` when whole numbers are expected), `None` when optional and missing.

        Raises:
            InvalidStudyNumberError: If it is not a finite number, not whole when expected, or out of range.
        """
        expected = self._range(low, high, strict_low, integer)
        if value is None and optional:
            return None
        if isinstance(value, (bool, date, list, dict)) or value is None:
            raise InvalidStudyNumberError(kind, repr(value), expected)
        try:
            number = float(value.strip()) if isinstance(value, str) else float(value)
        except (TypeError, ValueError) as e:
            raise InvalidStudyNumberError(kind, repr(value), expected) from e
        if not math.isfinite(number) or (integer and not number.is_integer()):
            raise InvalidStudyNumberError(kind, repr(value), expected)
        too_low = low is not None and (number <= low if strict_low else number < low)
        if too_low or (high is not None and number > high):
            raise InvalidStudyNumberError(kind, repr(value), expected)
        return int(number) if integer else number

    def choice(self, value: RawValue, kind: str, choices: Sequence[str], optional: bool = False) -> Optional[str]:
        """Check a value among allowed ones (an enum value).

        Args:
            value (RawValue): The raw value (an enum member is a text).
            kind (str): What the value is.
            choices (Sequence[str]): The allowed values.
            optional (bool): Whether it may be `None`.

        Returns:
            Optional[str]: The value, trimmed, `None` when optional and missing.

        Raises:
            InvalidStudyChoiceError: If it is not one of the allowed values.
        """
        if value is None and optional:
            return None
        text = value.strip() if isinstance(value, str) else None
        if text is None or text not in choices:
            raise InvalidStudyChoiceError(kind, repr(value), list(choices))
        return text

    def day(self, value: RawValue, kind: str, optional: bool = False) -> Optional[date]:
        """Check a date.

        Args:
            value (RawValue): The raw value: a date, a date-time (its day is kept) or an ISO text.
            kind (str): What the date is.
            optional (bool): Whether it may be `None`.

        Returns:
            Optional[date]: The date, `None` when optional and missing.

        Raises:
            InvalidStudyDateError: If it is not a date.
        """
        if value is None and optional:
            return None
        if isinstance(value, datetime):
            return value.date()
        if isinstance(value, date):
            return value
        if isinstance(value, str):
            try:
                return date.fromisoformat(value.strip()[:10])
            except ValueError as e:
                raise InvalidStudyDateError(kind, value) from e
        raise InvalidStudyDateError(kind, repr(value))

    def moment(self, value: RawValue, kind: str, optional: bool = False) -> Optional[datetime]:
        """Check a date-time.

        Args:
            value (RawValue): The raw value: a date-time or an ISO text.
            kind (str): What the date-time is.
            optional (bool): Whether it may be `None`.

        Returns:
            Optional[datetime]: The date-time, `None` when optional and missing.

        Raises:
            InvalidStudyDateError: If it is not a date-time.
        """
        if value is None and optional:
            return None
        if isinstance(value, datetime):
            return value
        if isinstance(value, str):
            try:
                return datetime.fromisoformat(value.strip())
            except ValueError as e:
                raise InvalidStudyDateError(kind, value) from e
        raise InvalidStudyDateError(kind, repr(value))

    def flag(self, value: RawValue, kind: str) -> bool:
        """Check a yes-or-no value.

        Args:
            value (RawValue): The raw value.
            kind (str): What the flag is.

        Returns:
            bool: The flag.

        Raises:
            InvalidStudyFlagError: If it is not a boolean.
        """
        if not isinstance(value, bool):
            raise InvalidStudyFlagError(kind, repr(value))
        return value

    def items(self, value: RawValue, kind: str, expected: str, minimum: int = 0) -> List[JsonValue]:
        """Check a list.

        Args:
            value (RawValue): The raw value (a list or a tuple).
            kind (str): What the list is.
            expected (str): What its items are.
            minimum (int): Its fewest items.

        Returns:
            List[JsonValue]: The items.

        Raises:
            InvalidStudyListError: If it is not a list, or holds too few items.
        """
        if not isinstance(value, (list, tuple)) or len(value) < minimum:
            least = f"at least {minimum} " if minimum else ""
            raise InvalidStudyListError(kind, f"a list of {least}{expected}")
        return list(value)

    def texts(self, value: RawValue, kind: str, maximum: int) -> List[str]:
        """Check a list of texts.

        Args:
            value (RawValue): The raw value.
            kind (str): What the texts are.
            maximum (int): The most characters of each.

        Returns:
            List[str]: The texts, trimmed.

        Raises:
            InvalidStudyListError: If it is not a list of texts of 1 to `maximum` characters.
        """
        expected = f"texts of 1 to {maximum} characters"
        texts: List[str] = []
        for item in self.items(value, kind, expected):
            try:
                text = self.text(item, kind, maximum)
            except StudyModelError as e:
                raise InvalidStudyListError(kind, f"a list of {expected} ({e.message})") from e
            if text is not None:
                texts.append(text)
        return texts

    def mapping(self, value: RawValue, kind: str, expected: str) -> Dict[str, JsonValue]:
        """Check a mapping keyed by texts.

        Args:
            value (RawValue): The raw value.
            kind (str): What the mapping is.
            expected (str): What its values are.

        Returns:
            Dict[str, JsonValue]: The mapping.

        Raises:
            InvalidStudyListError: If it is not a mapping keyed by texts.
        """
        if not isinstance(value, dict) or not all(isinstance(key, str) for key in value):
            raise InvalidStudyListError(kind, f"a mapping of {expected} by name")
        return dict(value)

    def numbers(self, value: RawValue, kind: str) -> Dict[str, float]:
        """Check a mapping of finite numbers keyed by texts.

        Args:
            value (RawValue): The raw value.
            kind (str): What the numbers are.

        Returns:
            Dict[str, float]: The numbers, by name.

        Raises:
            InvalidStudyListError: If it is not a mapping of finite numbers keyed by texts.
        """
        numbers: Dict[str, float] = {}
        for key, item in self.mapping(value, kind, "finite numbers").items():
            try:
                number = self.number(item, f"{kind} {key}")
            except StudyModelError as e:
                raise InvalidStudyListError(kind, f"a mapping of finite numbers by name ({e.message})") from e
            if number is not None:
                numbers[key] = number
        return numbers

    def labels(self, value: RawValue, kind: str, maximum: int) -> Dict[str, str]:
        """Check a mapping of texts keyed by texts.

        Args:
            value (RawValue): The raw value.
            kind (str): What the texts are.
            maximum (int): The most characters of each.

        Returns:
            Dict[str, str]: The texts, by name.

        Raises:
            InvalidStudyListError: If it is not a mapping of texts of 1 to `maximum` characters keyed by texts.
        """
        expected = f"texts of 1 to {maximum} characters"
        labels: Dict[str, str] = {}
        for key, item in self.mapping(value, kind, expected).items():
            try:
                text = self.text(item, f"{kind} {key}", maximum)
            except StudyModelError as e:
                raise InvalidStudyListError(kind, f"a mapping of {expected} by name ({e.message})") from e
            if text is not None:
                labels[key] = text
        return labels

    def points(self, value: RawValue, kind: str) -> List[Tuple[date, float]]:
        """Check the points of a series: `(date, value)` pairs.

        Args:
            value (RawValue): The raw points.
            kind (str): What the points are.

        Returns:
            List[Tuple[date, float]]: The points, sorted by date.

        Raises:
            InvalidStudyListError: If it is not a list of pairs, or a pair holds no date or no finite number.
        """
        expected = "(date, number) pairs"
        points: List[Tuple[date, float]] = []
        for item in self.items(value, kind, expected):
            if not isinstance(item, (list, tuple)) or len(item) != 2:
                raise InvalidStudyListError(kind, f"a list of {expected}")
            try:
                day = self.day(item[0], kind)
                number = self.number(item[1], kind)
            except StudyModelError as e:
                raise InvalidStudyListError(kind, f"a list of {expected} ({e.message})") from e
            if day is None or number is None:
                raise InvalidStudyListError(kind, f"a list of {expected}")
            points.append((day, number))
        return sorted(points, key=lambda point: point[0])
